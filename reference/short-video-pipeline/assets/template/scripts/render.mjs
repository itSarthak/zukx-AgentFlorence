// Frame-exact export: seek the Framer Motion timeline, screenshot, pipe to ffmpeg.
//   node scripts/render.mjs                  -> out/short.mp4
//   node scripts/render.mjs --stills 1,5,9   -> out/stills/*.png
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "vite";
import puppeteer from "puppeteer-core";

const root = path.resolve(import.meta.dirname, "..");
const FPS = 30;
const { duration } = JSON.parse(fs.readFileSync(path.join(root, "src/timing.json"), "utf8"));
const stillsArg = process.argv.indexOf("--stills");
const stills = stillsArg > -1 ? process.argv[stillsArg + 1].split(",").map(Number) : null;

const server = await createServer({ root, server: { port: 5199 }, logLevel: "warn" });
await server.listen();
const browser = await puppeteer.launch({
  executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", // set CHROME_PATH on Linux/Windows
  args: ["--force-color-profile=srgb", "--hide-scrollbars"],
});

try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
  await page.goto(`${server.resolvedUrls.local[0]}?render=1`, { waitUntil: "networkidle0" });
  await page.waitForFunction("window.__ready === true", { timeout: 30000 });

  if (stills) {
    fs.mkdirSync(path.join(root, "out/stills"), { recursive: true });
    for (const t of stills) {
      await page.evaluate((s) => window.__seek(s), t);
      await page.screenshot({ path: path.join(root, `out/stills/t${t.toFixed(1)}.png`) });
    }
  } else {
    fs.mkdirSync(path.join(root, "out"), { recursive: true });
    const outFile = path.join(root, "out/short.mp4");
    const ffmpeg = spawn(
      "ffmpeg",
      [
        "-y", "-v", "error",
        "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "png", "-i", "-",
        "-i", path.join(root, "public/audio/voice.wav"),
        // RGB frames -> limited-range BT.709 yuv420p, tagged, so players do not guess (JPEG input gave yuvj420p).
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "17",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        outFile,
      ],
      { stdio: ["pipe", "inherit", "inherit"] }
    );
    const total = Math.ceil(duration * FPS);
    for (let f = 0; f < total; f++) {
      await page.evaluate((s) => window.__seek(s), f / FPS);
      const frame = await page.screenshot({ type: "png" });
      if (!ffmpeg.stdin.write(frame)) await once(ffmpeg.stdin, "drain");
      if (f % 90 === 0) console.log(`frame ${f}/${total}`);
    }
    ffmpeg.stdin.end();
    const [code] = await once(ffmpeg, "close");
    if (code !== 0) throw new Error(`ffmpeg exited ${code}`);
    console.log(`wrote ${outFile}`);
  }
  if (errors.length) {
    console.log("Page errors:\n" + [...new Set(errors)].join("\n"));
    process.exitCode = 1;
  }
} finally {
  await browser.close();
  await server.close();
}

// Frame-exact export: seek the clock, screenshot, pipe to ffmpeg with explicit limited-range BT.709.
import { spawn } from "node:child_process";
import { once } from "node:events";

export { buildScene } from "./build.mjs";
export { openStage } from "./stage.mjs";

export const FPS = 30;
export const frameCount = (duration, fps = FPS) => Math.ceil(duration * fps - 1e-6);

export async function stills(stage, times) {
  const images = [];
  for (const seconds of times) {
    await stage.seek(seconds);
    images.push(Buffer.from(await stage.screenshot()));
  }
  return images;
}

export async function exportVideo(stage, { audio, duration, out, fps = FPS }) {
  const ffmpeg = spawn(
    "ffmpeg",
    [
      "-y", "-v", "error",
      "-f", "image2pipe", "-framerate", String(fps), "-c:v", "png", "-i", "-",
      "-i", audio,
      // setparams tags the frames themselves; without it newer ffmpeg drops the primaries and transfer.
      "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
      "-c:v", "libx264", "-preset", "medium", "-crf", "18",
      "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
      "-c:a", "aac", "-b:a", "192k", "-t", String(duration), "-movflags", "+faststart",
      out,
    ],
    { stdio: ["pipe", "ignore", "pipe"] },
  );
  let log = "";
  ffmpeg.stderr.on("data", (chunk) => (log += chunk));
  ffmpeg.stdin.on("error", () => {}); // the exit code below reports the reason
  const closed = once(ffmpeg, "close");
  try {
    for (let frame = 0; frame < frameCount(duration, fps); frame++) {
      await stage.seek(frame / fps);
      const image = await stage.screenshot();
      if (!ffmpeg.stdin.write(image)) await Promise.race([once(ffmpeg.stdin, "drain"), closed]);
      if (ffmpeg.exitCode !== null) break;
    }
  } finally {
    ffmpeg.stdin.end();
  }
  const [code] = await closed;
  if (code !== 0) throw new Error(`ffmpeg exited ${code}: ${log.slice(-500)}`);
}

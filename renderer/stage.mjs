// A browser page served from memory that can reach nothing else.
import puppeteer from "puppeteer";

const ORIGIN = "http://scene.invalid";
// No eval and no connections: scene code cannot build code from strings or talk to anything.
export const CSP =
  "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'";
const HTML = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/style.css"><style>html,body{margin:0;background:#000000;overflow:hidden}</style>
</head><body><div id="root"></div><script src="/bundle.js"></script></body></html>`;

export const CHROME_ARGS = [
  "--force-color-profile=srgb",
  "--hide-scrollbars",
  "--font-render-hinting=none",
  "--disable-background-networking",
  "--disable-component-update",
  "--host-resolver-rules=MAP * ~NOTFOUND",
];

export async function openStage({ js, css }, { args = [], timeoutMs = 30000 } = {}) {
  const browser = await puppeteer.launch({
    headless: true,
    args: [...CHROME_ARGS, ...args],
    executablePath: process.env.CHROME_PATH || undefined,
  });
  const errors = [];
  const blocked = [];
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
    await page.setRequestInterception(true);
    const served = {
      [`${ORIGIN}/`]: { contentType: "text/html", body: HTML, headers: { "Content-Security-Policy": CSP } },
      [`${ORIGIN}/bundle.js`]: { contentType: "text/javascript", body: js },
      [`${ORIGIN}/style.css`]: { contentType: "text/css", body: css },
    };
    page.on("request", (request) => {
      const url = request.url();
      if (served[url]) return void request.respond({ status: 200, ...served[url] });
      if (url.startsWith("data:")) return void request.continue();
      blocked.push(url.slice(0, 200));
      return void request.abort("blockedbyclient");
    });
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    await page.goto(`${ORIGIN}/`, { waitUntil: "load", timeout: timeoutMs });
    await page.waitForFunction("window.__ready === true", { timeout: timeoutMs }).catch(() => {
      const said = errors.join("; ") || "no error reported";
      // The library's own message does not say what is wrong, so a writer cannot correct it.
      const hint = said.includes(".get is not a function")
        ? ". useTransform needs a motion value such as `time`, not a number"
        : "";
      throw new Error(`the scene did not start: ${said}${hint}`);
    });
    return {
      page,
      errors,
      blocked,
      seek: (seconds) => page.evaluate((s) => window.__seek(s), seconds),
      screenshot: () => page.screenshot({ type: "png" }),
      close: () => browser.close(),
    };
  } catch (error) {
    await browser.close();
    throw error;
  }
}

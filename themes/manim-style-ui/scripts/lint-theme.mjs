#!/usr/bin/env node
// Checks files against the manim-style-ui tokens. No dependencies.
//   node lint-theme.mjs <file|dir> [...] [--json] [--strict-timeline] [--tokens path/to/tokens.json]
// Exit code 1 if any ERROR is found; warnings never fail the run.
//   ERROR  off-palette hex color, sans-serif font, white background, (strict) wall-clock animation APIs
//   WARN   rgb()/hsl()/named colors, gradients and shadows, non-serif font stack, text under 34 px, branding strings
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const argv = process.argv.slice(2);
const flag = (n) => argv.includes(n);
const opt = (n) => (argv.includes(n) ? argv[argv.indexOf(n) + 1] : null);
const targets = argv.filter((a, i) => !a.startsWith("--") && argv[i - 1] !== "--tokens");
if (!targets.length) {
  console.error("usage: node lint-theme.mjs <file|dir> [...] [--json] [--strict-timeline] [--tokens tokens.json]");
  process.exit(2);
}

const tokens = JSON.parse(fs.readFileSync(opt("--tokens") ?? path.join(here, "../tokens/tokens.json"), "utf8"));
const allowed = new Set();
(function collect(o) {
  for (const v of Object.values(o)) {
    if (typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v)) allowed.add(v.toUpperCase());
    else if (v && typeof v === "object") collect(v);
  }
})(tokens.color);
const MIN_TEXT = tokens.typography.scale.minimumReadable;

const EXT = new Set([".css", ".html", ".htm", ".svg", ".js", ".mjs", ".jsx", ".ts", ".tsx", ".vue"]);
const SKIP = new Set(["node_modules", ".git", "out", "dist", ".vite"]);
function* walk(p) {
  const st = fs.statSync(p);
  if (st.isFile()) return yield p;
  for (const f of fs.readdirSync(p)) if (!SKIP.has(f)) yield* walk(path.join(p, f));
}

const SANS = ["sans-serif", "arial", "helvetica", "inter", "roboto", "system-ui", "-apple-system", "segoe", "verdana", "open sans", "montserrat", "poppins", "sf pro"];
const SERIF = ["katex_main", "katex_math", "cmu serif", "latin modern", "computer modern", "serif", "georgia", "times"];
const NAMED = ["red", "green", "blue", "yellow", "orange", "purple", "pink", "gray", "grey", "cyan", "magenta", "teal", "gold", "brown", "lime", "navy", "maroon", "silver", "violet", "indigo", "coral", "crimson"];
const findings = [];
const add = (file, line, level, rule, message) => findings.push({ file, line, level, rule, message });

const norm = (h) => {
  h = h.slice(1);
  if (h.length === 3) h = [...h].map((c) => c + c).join("");
  return "#" + h.slice(0, 6).toUpperCase();
};

for (const t of targets) {
  for (const file of walk(t)) {
    if (!EXT.has(path.extname(file))) continue;
    const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
    lines.forEach((raw, i) => {
      const n = i + 1;
      const line = raw.length > 2000 ? raw.slice(0, 2000) : raw; // skip megabyte base64 blobs
      if (/base64,/.test(line)) return;

      // colors
      for (const m of line.matchAll(/(?<![\w&/])#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w-])/g)) {
        const before = line.slice(Math.max(0, m.index - 12), m.index);
        if (/url\(\s*["']?$/.test(before) || /href\s*=\s*["']?$/.test(before)) continue; // fragment ids
        const hex = norm(m[0]);
        if (!allowed.has(hex)) add(file, n, "ERROR", "palette", `${m[0]} is not in tokens.color`);
      }
      if (/\b(rgba?|hsla?)\(/i.test(line)) add(file, n, "WARN", "color-function", "use palette hex values, not rgb()/hsl()");
      const named = line.match(new RegExp(`\\b(?:fill|stroke|color|background(?:-color|Color)?)\\s*[:=]\\s*["']?\\s*(${NAMED.join("|")})\\b`, "i"));
      if (named) add(file, n, "WARN", "named-color", `named color "${named[1]}": use a palette hex`);
      if (/background(?:-color|Color)?\s*[:=]\s*["']?\s*(#fff(?:fff)?\b|white\b)/i.test(line)) add(file, n, "ERROR", "background", "white background; the canvas is #000000");
      if (/(linear|radial|conic)-gradient\(|box-?shadow|text-?shadow|drop-?shadow/i.test(line)) add(file, n, "WARN", "decoration", "gradients and shadows are not part of the look (a faint grid made of gradients is fine)");

      // fonts
      const ff = line.match(/(?:font-family|fontFamily)\s*[:=]\s*(?:\{?\s*)?(["'`]?)([^;}]*)/);
      if (ff && ff[2] && !/var\(/.test(ff[2])) {
        const v = ff[2].toLowerCase();
        if (SANS.some((s) => v.includes(s))) add(file, n, "ERROR", "font", `sans-serif font in "${ff[2].replace(/["'`{}]/g, "").trim().slice(0, 60)}"; use the serif stack`);
        else if (!SERIF.some((s) => v.includes(s))) add(file, n, "WARN", "font", `font stack "${ff[2].replace(/["'`{}]/g, "").trim().slice(0, 60)}" has no serif family`);
      }

      // text size
      for (const m of line.matchAll(/font-?[sS]ize\s*[:=]\s*\{?\s*["']?(\d+(?:\.\d+)?)(?:px)?/g)) {
        if (Number(m[1]) < MIN_TEXT) add(file, n, "WARN", "text-size", `${m[1]} px is under ${MIN_TEXT} px; fine only for an optional footer`);
      }

      // branding
      if (/pi[ _-]?creature|3blue1brown|3b1b|sanderson/i.test(line)) add(file, n, "WARN", "branding", "reference-channel branding must not appear in the output");

      // determinism
      if (flag("--strict-timeline")) {
        if (/\b(whileInView|whileHover|whileTap|layoutId|AnimatePresence)\b|\banimate=\{|\btransition=\{|@keyframes|\banimation\s*:|\btransition\s*:|\bsetInterval\(|\bspring\(/.test(line)) {
          add(file, n, "ERROR", "timeline", "wall-clock animation API; drive everything from one seekable time value");
        }
      }
    });
  }
}

const errors = findings.filter((f) => f.level === "ERROR").length;
const warns = findings.length - errors;
if (flag("--json")) {
  console.log(JSON.stringify({ errors, warnings: warns, findings }, null, 2));
} else {
  for (const f of findings) console.log(`${f.file}:${f.line}  ${f.level.padEnd(5)}  ${f.rule.padEnd(14)} ${f.message}`);
  console.log(`\n${errors} error(s), ${warns} warning(s)`);
}
process.exit(errors ? 1 : 0);

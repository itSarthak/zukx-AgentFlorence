// Runs the deterministic part of workflow.json, with gates that stop on the first failure.
//   node scripts/pipeline.mjs --list
//   node scripts/pipeline.mjs                      gate-audio, gate-cues, render, gate-video, contact-sheet
//   node scripts/pipeline.mjs --only gate-video    run chosen stages
//   node scripts/pipeline.mjs --only tts -- shubh_en_narration 1.3   (calls the paid API, regenerates audio)
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";

const root = path.resolve(import.meta.dirname, "..");
const wf = JSON.parse(fs.readFileSync(path.join(root, "workflow.json"), "utf8"));
const L = wf.limits;
const argv = process.argv.slice(2);
const dd = argv.indexOf("--");
const passthrough = dd > -1 ? argv.slice(dd + 1) : [];
const own = dd > -1 ? argv.slice(0, dd) : argv;
const only = own.includes("--only") ? own[own.indexOf("--only") + 1].split(",") : null;

const sh = (cmd, args, opts = {}) => spawnSync(cmd, args, { cwd: root, encoding: "utf8", maxBuffer: 1 << 26, ...opts });
const file = (...p) => path.join(root, ...p);
const read = (...p) => fs.readFileSync(file(...p), "utf8");
const probe = (f) => JSON.parse(sh("ffprobe", ["-v", "error", "-show_streams", "-show_format", "-of", "json", f]).stdout);
const loudness = (f) => {
  const err = sh("ffmpeg", ["-i", f, "-af", `loudnorm=I=${L.targetLufs}:TP=-1.5:LRA=11:print_format=json`, "-f", "null", "-"]).stderr;
  return JSON.parse(err.slice(err.lastIndexOf("{"), err.lastIndexOf("}") + 1));
};
const peak = (f) => {
  const m = sh("ffmpeg", ["-i", f, "-af", "volumedetect", "-vn", "-f", "null", "-"]).stderr.match(/max_volume: (-?[\d.]+) dB/);
  return m ? Number(m[1]) : NaN;
};

let failures = 0;
const check = (ok, msg) => {
  console.log(`  ${ok ? "✓" : "✗"} ${msg}`);
  if (!ok) failures++;
};

const stages = {
  tts: () => run("node", ["scripts/tts.mjs", ...passthrough]),

  "gate-audio": () => {
    const t = JSON.parse(read("src/timing.json"));
    const w = t.words;
    check(w.length > 0, `${w.length} words in timing.json`);
    check(t.duration >= L.minDuration && t.duration <= L.maxDuration, `duration ${t.duration.toFixed(2)}s within ${L.minDuration}-${L.maxDuration}s`);
    check(w.every((x) => Number.isFinite(x.start) && Number.isFinite(x.end) && x.start <= x.end), "every word has start <= end");
    check(w.every((x, i) => i === 0 || x.start >= w[i - 1].start), "word starts never go backwards");
    check(w[w.length - 1].end <= t.duration, "last word ends before the audio does");
    const wav = Number(probe(file("public/audio/voice.wav")).format.duration);
    check(Math.abs(wav - t.duration) < 0.05, `voice.wav (${wav.toFixed(2)}s) matches timing.json`);
    const pk = peak(file("public/audio/voice.wav"));
    check(pk <= L.maxPeakDb, `peak ${pk} dB is not clipping (limit ${L.maxPeakDb})`);
  },

  "gate-cues": () => {
    const n = JSON.parse(read("src/timing.json")).words.length;
    const cues = [...read("src/cues.js").matchAll(/(\w+):\s*w\((\d+)\)/g)].map((m) => [m[1], Number(m[2])]);
    check(cues.length > 0, `${cues.length} cues parsed from cues.js`);
    check(cues.every(([, i]) => i < n), `every cue index is below the word count (${n})`);
    check(cues.every(([, i], k) => k === 0 || i >= cues[k - 1][1]), "cues are in non-decreasing word order");
    const b = (read("src/cues.js") + "\n" + (fs.existsSync(file("src/Captions.jsx")) ? read("src/Captions.jsx") : "")).match(/BREAKS\s*=\s*\[([^\]]*)\]/);
    const breaks = b ? b[1].split(",").map((x) => Number(x.trim())) : [];
    check(breaks.length > 0 && breaks[0] === 0, "caption breaks start at word 0");
    check(breaks.every((x, k) => k === 0 || x > breaks[k - 1]) && breaks.at(-1) < n, "caption breaks increase and stay inside the script");
  },

  render: () => run("node", ["scripts/render.mjs"]),

  "gate-video": () => {
    const out = file("out/short.mp4");
    const t = JSON.parse(read("src/timing.json"));
    const p = probe(out);
    const v = p.streams.find((s) => s.codec_type === "video");
    const a = p.streams.find((s) => s.codec_type === "audio");
    check(v?.codec_name === "h264" && v.pix_fmt === "yuv420p", `video ${v?.codec_name} ${v?.pix_fmt} (yuvj420p = full range, wrong)`);
    check(v?.color_range === "tv" && v?.color_space === "bt709", `color range ${v?.color_range}, matrix ${v?.color_space}`);
    check(v?.width === L.width && v?.height === L.height, `size ${v?.width}x${v?.height}`);
    check(v?.r_frame_rate === `${L.fps}/1`, `frame rate ${v?.r_frame_rate}`);
    check(a?.codec_name === "aac", `audio ${a?.codec_name}`);
    const d = Number(p.format.duration);
    check(Math.abs(d - t.duration) < 0.15, `duration ${d.toFixed(2)}s is within 0.15s of the narration (${t.duration.toFixed(2)}s)`);
    const i = Number(loudness(out).input_i);
    check(Math.abs(i - L.targetLufs) <= L.lufsTolerance, `loudness ${i} LUFS (target ${L.targetLufs} ± ${L.lufsTolerance})`);
  },

  "contact-sheet": () => {
    const out = file("out/short.mp4");
    const d = Number(probe(out).format.duration);
    const tmp = file("out/.contact");
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.mkdirSync(tmp, { recursive: true });
    for (let i = 0; i < 12; i++) {
      sh("ffmpeg", ["-y", "-v", "error", "-ss", String((d * (i + 0.5)) / 12), "-i", out, "-frames:v", "1", path.join(tmp, `${String(i).padStart(2, "0")}.png`)]);
    }
    const r = sh("ffmpeg", ["-y", "-v", "error", "-pattern_type", "glob", "-i", path.join(tmp, "*.png"), "-vf", "scale=360:640,tile=6x2:padding=12:color=0x333333", "-frames:v", "1", file("out/contact_sheet.jpg")]);
    check(r.status === 0, "wrote out/contact_sheet.jpg (open it and look)");
    fs.rmSync(tmp, { recursive: true, force: true });
  },
};

function run(cmd, args) {
  const r = spawnSync(cmd, args, { cwd: root, stdio: "inherit" });
  check(r.status === 0, `${cmd} ${args.join(" ")} exited ${r.status}`);
}

if (own.includes("--list")) {
  for (const s of wf.stages) {
    const runnable = stages[s.id] ? "runnable" : "manual  ";
    console.log(`${runnable}  ${s.kind.padEnd(13)} ${s.id.padEnd(15)} ${s.title}${s.determinism ? "  [" + s.determinism + "]" : ""}`);
  }
  process.exit(0);
}

const order = only ?? ["gate-audio", "gate-cues", "render", "gate-video", "contact-sheet"];
for (const id of order) {
  if (!stages[id]) {
    console.error(`"${id}" is a manual stage (see workflow.json) or does not exist`);
    process.exit(2);
  }
  console.log(`\n▶ ${id}`);
  stages[id]();
  if (failures) {
    console.error(`\n✗ stopped: ${failures} check(s) failed in "${id}"`);
    process.exit(1);
  }
}
console.log("\n✓ all stages passed");

// Narration via Sarvam TTS -> loudness-normalised voice.wav -> Sarvam STT word times -> src/timing.json
//   node scripts/tts.mjs --dry      print the request, call nothing
//   node scripts/tts.mjs            generate (refuses if voice.wav + timing.json already exist)
//   node scripts/tts.mjs --force    regenerate. Output differs every run; re-check src/cues.js afterwards.
// Settings live in video.config.json. The API key is SARVAM_API, in .env here or in any parent folder.
import fs from "node:fs";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";

const root = path.resolve(import.meta.dirname, "..");
const cfg = JSON.parse(fs.readFileSync(path.join(root, "video.config.json"), "utf8"));
const force = process.argv.includes("--force");
const dry = process.argv.includes("--dry");

const SCRIPT = cfg.script.join(" "); // spaces, not line breaks: line breaks add long pauses
const request = {
  text: SCRIPT,
  language_code: "en-IN",
  model: cfg.model,
  speaker: cfg.speaker,
  pace: cfg.pace,
  temperature: 0.5,
  speech_sample_rate: 48000,
  output_audio_codec: "wav",
  enable_preprocessing: false, // numbers are spelled out in the script instead
};
const wordCount = SCRIPT.split(/\s+/).length;
console.log(`${wordCount} words, speaker=${cfg.speaker}, model=${cfg.model}, pace=${cfg.pace}, tempo=${cfg.tempo}`);
console.log(`expected length about ${(wordCount / 3.3).toFixed(1)}s at the 1.15x tempo (about 3.3 words/s)`);
if (dry) {
  console.log(JSON.stringify(request, null, 2));
  process.exit(0);
}

const audioDir = path.join(root, "public/audio");
const out = path.join(audioDir, "voice.wav");
const timingPath = path.join(root, "src/timing.json");
if (!force && fs.existsSync(out) && fs.existsSync(timingPath)) {
  console.error("voice.wav and timing.json already exist. TTS is not deterministic and costs money; pass --force to regenerate.");
  process.exit(1);
}

function findKey() {
  for (let dir = root; ; dir = path.dirname(dir)) {
    const f = path.join(dir, ".env");
    if (fs.existsSync(f)) {
      const m = fs.readFileSync(f, "utf8").match(/^SARVAM_API\s*=\s*["']?([^"'\r\n]+)/m);
      if (m) return m[1].trim();
    }
    if (dir === path.dirname(dir)) throw new Error("SARVAM_API not found in .env here or in any parent folder");
  }
}
const apiKey = process.env.SARVAM_API ?? findKey();

async function ok(res) {
  if (!res.ok) throw new Error(`Sarvam ${res.status}: ${await res.text()}`);
  return res.json();
}

fs.mkdirSync(audioDir, { recursive: true });
const tts = await ok(
  await fetch("https://api.sarvam.ai/text-to-speech", {
    method: "POST",
    headers: { "api-subscription-key": apiKey, "Content-Type": "application/json" },
    body: JSON.stringify(request),
  })
);
const raw = path.join(audioDir, `raw_${cfg.speaker}.wav`);
fs.writeFileSync(raw, Buffer.from(tts.audios[0], "base64"));

// Two-pass loudness normalisation (-14 LUFS). The pace setting plateaus near 1.3, so speed up with
// pitch-preserving atempo; silenceremove trims long gaps; adelay/apad leave a breath at each end.
const target = "loudnorm=I=-14:TP=-1.5:LRA=11";
const pass1 = spawnSync("ffmpeg", ["-i", raw, "-af", `${target}:print_format=json`, "-f", "null", "-"], { encoding: "utf8" });
const m = JSON.parse(pass1.stderr.slice(pass1.stderr.lastIndexOf("{"), pass1.stderr.lastIndexOf("}") + 1));
execFileSync("ffmpeg", [
  "-y", "-v", "error", "-i", raw,
  "-af",
  `silenceremove=stop_periods=-1:stop_duration=0.2:stop_threshold=-45dB:stop_silence=0.16,atempo=${cfg.tempo},${target}:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true,adelay=${cfg.lead * 1000}:all=1,apad=pad_dur=${cfg.tail}`,
  "-ar", "48000", "-ac", "2", out,
]);
const duration = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out]).toString());

// Word times from speech-to-text (REST limit: 30 s of audio).
const form = new FormData();
form.append("model", "saaras:v4");
form.append("mode", "verbatim");
form.append("language_code", "en-IN");
form.append("timestamp_granularity", "word");
form.append("file", new Blob([fs.readFileSync(out)], { type: "audio/wav" }), "voice.wav");
const stt = await ok(await fetch("https://api.sarvam.ai/speech-to-text", { method: "POST", headers: { "api-subscription-key": apiKey }, body: form }));

// STT re-spells things ("don't" -> "do not", "CPU" -> "C P U"), so align character by character (LCS)
// and give each SCRIPT word its spoken start/end. Captions and cues then use script words 1:1.
function align(script, heard) {
  const norm = (w) => w.toLowerCase().replace(/[^a-z0-9]/g, "");
  const a = script.flatMap((w, i) => [...norm(w)].map((c) => ({ c, i })));
  const b = heard.flatMap((w) => [...norm(w.text)].map((c) => ({ c, start: w.start, end: w.end })));
  const L = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      L[i][j] = a[i].c === b[j].c ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const words = script.map((text) => ({ text, start: null, end: null }));
  for (let i = 0, j = 0; i < a.length && j < b.length; ) {
    if (a[i].c === b[j].c && L[i][j] === L[i + 1][j + 1] + 1) {
      const w = words[a[i].i];
      w.start ??= b[j].start;
      w.end = b[j].end;
      i++, j++;
    } else if (L[i + 1][j] >= L[i][j + 1]) i++;
    else j++;
  }
  const estimated = [];
  words.forEach((w, i) => {
    if (w.start !== null) return;
    w.start = words[i - 1]?.end ?? 0;
    w.end = w.start + 0.2;
    estimated.push(i);
  });
  return { words, estimated };
}

const { words, estimated } = align(SCRIPT.split(/\s+/), stt.words ?? stt.timestamps);
if (estimated.length) console.warn(`no timing match, estimated: ${estimated.map((i) => `${i}:${words[i].text}`).join(", ")}`);
fs.writeFileSync(timingPath, JSON.stringify({ request: { ...request, text: undefined }, tempo: cfg.tempo, duration, transcript: stt.transcript, estimated, words }, null, 2));
console.log(`duration=${duration.toFixed(2)}s`);
console.log(stt.transcript);
console.log(words.map((w, i) => `${i}:${w.text}@${w.start}`).join("  "));

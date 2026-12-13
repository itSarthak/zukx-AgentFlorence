import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "af-test-"));

/** Timings like the workflow sends: one entry per script word. */
export function timing(duration, text = "One idea becomes clear when the picture changes with it.") {
  const tokens = text.split(" ");
  const step = (duration - 0.2) / tokens.length;
  return {
    duration,
    words: tokens.map((word, i) => ({ text: word, start: 0.1 + i * step, end: 0.1 + i * step + step * 0.8 })),
  };
}

/** A tone near -14 LUFS, as the processed narration is. */
export function tone(file, duration) {
  execFileSync("ffmpeg", [
    "-y", "-v", "error", "-f", "lavfi", "-i", `sine=frequency=440:sample_rate=48000:duration=${duration}`,
    "-filter:a", "volume=2.2", "-ac", "1", file,
  ]);
  return file;
}

export const probe = (file) =>
  JSON.parse(
    execFileSync("ffprobe", ["-v", "error", "-show_streams", "-show_format", "-of", "json", file]).toString(),
  );

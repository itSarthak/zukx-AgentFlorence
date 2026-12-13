// The delivered file itself is probed: codec, colour, size, rate, duration and loudness.
import { spawnSync } from "node:child_process";

function run(command, args) {
  const result = spawnSync(command, args, { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 });
  if (result.status !== 0) throw new Error(`${command} failed: ${result.stderr?.slice(-300)}`);
  return result;
}

export function videoGate(file, audioSeconds) {
  const info = JSON.parse(run("ffprobe", ["-v", "error", "-show_streams", "-show_format", "-of", "json", file]).stdout);
  const video = info.streams.find((s) => s.codec_type === "video") ?? {};
  const audio = info.streams.find((s) => s.codec_type === "audio") ?? {};
  const duration = Number(info.format.duration);
  const problems = [];
  const expect = (name, actual, wanted) => {
    if (actual !== wanted) problems.push({ message: `${name} is ${actual}, not ${wanted}` });
  };
  expect("video codec", video.codec_name, "h264");
  expect("audio codec", audio.codec_name, "aac");
  expect("pixel format", video.pix_fmt, "yuv420p");
  expect("colour range", video.color_range, "tv");
  expect("colour space", video.color_space, "bt709");
  expect("colour primaries", video.color_primaries, "bt709");
  expect("colour transfer", video.color_transfer, "bt709");
  expect("width", video.width, 1080);
  expect("height", video.height, 1920);
  expect("frame rate", video.r_frame_rate, "30/1");
  if (!(Math.abs(duration - audioSeconds) <= 0.15)) {
    problems.push({ message: `duration ${duration.toFixed(2)} s differs from the narration's ${audioSeconds.toFixed(2)} s` });
  }
  const loudness = run("ffmpeg", ["-hide_banner", "-i", file, "-vn", "-af", "loudnorm=print_format=json", "-f", "null", "-"]).stderr;
  const measured = JSON.parse(loudness.slice(loudness.lastIndexOf("{"), loudness.lastIndexOf("}") + 1));
  const lufs = Number(measured.input_i);
  const peak = Number(measured.input_tp);
  if (!(Math.abs(lufs + 14) <= 1.5)) problems.push({ message: `loudness is ${lufs} LUFS, not -14 ±1.5` });
  if (!(peak < -1)) problems.push({ message: `true peak loudness is ${peak} dB, not below -1` });
  return { gate: "video", passed: problems.length === 0, detail: { problems, duration, lufs, peak } };
}

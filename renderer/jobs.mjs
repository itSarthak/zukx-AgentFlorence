// One job: build the scene with the fixed engine, then check it, take stills or render it.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { sha256 } from "./blobs.mjs";
import { cueGate } from "./gates/cues.mjs";
import { report } from "./gates/report.mjs";
import { stageGates } from "./gates/scene.mjs";
import { themeGate } from "./gates/theme.mjs";
import { videoGate } from "./gates/video.mjs";
import { checkScene } from "./policy/check.mjs";
import { FPS, buildScene, exportVideo, frameCount, openStage, stills } from "./render.mjs";

export const KINDS = ["check", "stills", "video"];
const JOB_TIMEOUT_MS = 8 * 60 * 1000;

/** Everything that can change a verdict or a frame, so a cached result is never reused across it. */
export function engineDigest(root = import.meta.dirname) {
  const files = [];
  const walk = (dir) => {
    if (!fs.existsSync(dir)) return;
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else files.push(full);
    }
  };
  for (const name of ["engine", "gates", "policy"]) walk(path.join(root, name));
  walk(path.join(root, "..", "themes"));
  for (const name of ["build.mjs", "stage.mjs", "blobs.mjs", "render.mjs", "jobs.mjs", "package-lock.json"]) {
    files.push(path.join(root, name));
  }
  const parts = files.sort().map((f) => `${path.relative(root, f)}:${sha256(fs.readFileSync(f))}`);
  const chrome = process.env.CHROME_PATH
    ? execFileSync(process.env.CHROME_PATH, ["--version"], { encoding: "utf8" })
    : "puppeteer"; // pinned by package-lock.json
  return sha256(`${process.version}\n${chrome}\n${parts.join("\n")}`);
}

export function validate(manifest) {
  if (!KINDS.includes(manifest?.kind)) throw new Error("unknown job kind");
  if (!manifest.fixture && !manifest.scene?.["Scene.jsx"]) throw new Error("a scene needs Scene.jsx");
  if (!manifest.timings) throw new Error("a job needs word timings");
  if (manifest.kind === "video" && !manifest.audio) throw new Error("a video job needs audio");
  if (manifest.fps !== undefined && manifest.fps !== FPS) throw new Error(`only ${FPS} fps is supported`);
}

export async function runJob(manifest, blobs, engine = engineDigest()) {
  const timing = JSON.parse(blobs.get(manifest.timings));
  const files = Object.fromEntries(
    Object.entries(manifest.scene ?? {}).map(([name, digest]) => [name, blobs.get(digest).toString("utf8")]),
  );
  const marks = { started: Date.now() };
  const gates = [];
  const artifacts = {};
  const finish = () => {
    marks.total_ms = Date.now() - marks.started;
    const outputs = [artifacts.video, ...(artifacts.stills ?? [])].filter(Boolean);
    const inputHash = sha256(JSON.stringify(manifest));
    return { artifacts, report: report(gates, { inputHash, outputs, engine }), timings: marks };
  };

  // Nothing is compiled before the allow-list has passed, in every kind of job.
  if (!manifest.fixture) {
    const policy = checkScene(files);
    gates.push({ gate: "imports", passed: policy.passed, detail: { problems: policy.problems.slice(0, 12) } });
    if (!policy.passed) return finish();
    if (manifest.kind === "check") {
      gates.push(themeGate(files, manifest.theme), cueGate(manifest.cues, timing));
    }
  }

  const work = fs.mkdtempSync(path.join(os.tmpdir(), "af-job-"));
  let stage;
  const deadline = setTimeout(() => stage?.close(), JOB_TIMEOUT_MS);
  try {
    try {
      const bundle = await buildScene({ files, fixture: manifest.fixture, timing, cues: manifest.cues });
      marks.build_ms = Date.now() - marks.started;
      stage = await openStage(bundle);
    } catch (error) {
      gates.push({ gate: "runtime", passed: false, detail: { problems: [{ message: String(error.message).slice(0, 800) }] } });
      return finish();
    }
    const before = Date.now();
    const frames = manifest.frames ?? frameCount(timing.duration);
    if (manifest.kind === "check") {
      const checked = await stageGates(stage, {
        duration: timing.duration,
        fps: FPS,
        frames,
        allowedNumbers: manifest.allowed_numbers ?? [],
      });
      gates.push(...checked.gates);
      if (checked.failingFrame) artifacts.stills = [blobs.put(checked.failingFrame)];
    }
    if (manifest.kind === "stills") {
      const times = (manifest.stills ?? []).slice(0, 12).map(Number);
      artifacts.stills = (await stills(stage, times)).map((image) => blobs.put(image));
    }
    if (manifest.kind === "video") {
      const audio = path.join(work, "audio.wav");
      fs.writeFileSync(audio, blobs.get(manifest.audio));
      const out = path.join(work, "video.mp4");
      await exportVideo(stage, { audio, duration: timing.duration, out });
      const verdict = videoGate(out, timing.duration);
      gates.push(verdict);
      if (verdict.passed) artifacts.video = blobs.put(fs.readFileSync(out));
    }
    marks.run_ms = Date.now() - before;
    const errors = [...new Set(stage.errors)];
    if (errors.length) {
      gates.push({ gate: "runtime", passed: false, detail: { problems: errors.slice(0, 5).map((message) => ({ message: message.slice(0, 300) })) } });
    }
    return finish();
  } finally {
    clearTimeout(deadline);
    await stage?.close().catch(() => {});
    fs.rmSync(work, { recursive: true, force: true });
  }
}

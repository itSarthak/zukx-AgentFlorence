// Every gate is shown to pass a good example and reject a bad one (Constitution I).
import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";

import { Blobs } from "../blobs.mjs";
import { networkGate } from "../gates/network.mjs";
import { videoGate } from "../gates/video.mjs";
import { runJob } from "../jobs.mjs";
import { buildScene, exportVideo, openStage, stills } from "../render.mjs";
import { timing, tmp, tone } from "./helpers.mjs";

const DURATION = 1;
const scene = (inner, pre = "") =>
  `import { C, T } from "@engine/components";\n${pre}export default function Scene({ time }) {\n  return (<g>${inner}</g>);\n}\n`;
const GOOD = scene('<T y={330} size={80} color={C.yellow}>One core, 8 users</T><rect x={300} y={600} width={400} height={400} fill={C.blue} />');

async function check(source, { cues = {}, numbers = ["8"] } = {}) {
  const blobs = new Blobs();
  const manifest = {
    kind: "check",
    scene: { "Scene.jsx": blobs.put(Buffer.from(source)) },
    timings: blobs.put(Buffer.from(JSON.stringify(timing(DURATION)))),
    cues,
    allowed_numbers: numbers,
    theme: "manim-style-ui",
  };
  const result = await runJob(manifest, blobs);
  const gates = Object.fromEntries(result.report.gates.map((g) => [g.gate, g]));
  return { ...result, gates, blobs };
}

test("a good scene passes every scene gate", async () => {
  const { report, gates } = await check(GOOD, { cues: { grow: { word: 2 } } });
  assert.deepEqual(
    report.gates.filter((g) => !g.passed),
    [],
  );
  assert.equal(report.passed, true);
  for (const name of ["imports", "theme", "cues", "layout", "numbers", "determinism", "network"]) {
    assert.ok(gates[name], name);
  }
});

const BAD = [
  ["imports", scene("", 'import fs from "node:fs";\n'), {}, /node:fs/],
  ["theme", scene('<rect x={300} y={600} width={90} height={90} fill="#123456" />'), {}, /123456/],
  ["layout", scene('<T y={700} size={90}>This line of text is much too wide to fit in the safe area</T>'), {}, /outside/],
  ["layout", scene('<T y={700} size={60}>First label</T><T y={710} size={60}>Second label</T>'), {}, /overlap/],
  ["layout", scene('<T y={1700} size={60}>Too low</T>'), {}, /below/],
  ["layout", scene('<rect x={300} y={1580} width={90} height={90} fill={C.red} />'), {}, /below/],
  ["numbers", scene('<T y={330} size={80}>99 users</T>'), {}, /99/],
  ["numbers", scene('<T y={330} size={80}>fifty users</T>'), {}, /50/],
  ["cues", GOOD, { cues: { a: { word: 99 } } }, /99/],
  ["cues", GOOD, { cues: { a: { word: 3 }, b: { word: 1 } } }, /order/],
];

for (const [gate, source, options, message] of BAD) {
  test(`${gate} blocks: ${message}`, async () => {
    const { report, gates, artifacts, blobs } = await check(source, options);
    assert.equal(report.passed, false);
    assert.equal(gates[gate].passed, false, JSON.stringify(report.gates));
    assert.match(JSON.stringify(gates[gate].detail), message);
    if (gate === "layout") assert.ok(blobs.has(artifacts.stills[0]), "the failing frame is returned");
  });
}

test("determinism blocks a frame that depends on what was drawn before", async () => {
  const source = `import { motion, useTransform } from "framer-motion";
import { C } from "@engine/components";
let calls = 0;
export default function Scene({ time }) {
  const x = useTransform(time, () => 100 + ((calls += 7) % 600));
  return <motion.rect style={{ x }} y={600} width={80} height={80} fill={C.blue} />;
}
`;
  const { gates } = await check(source);
  assert.equal(gates.determinism.passed, false);
});

test("network blocks any attempted connection and passes a quiet page", async () => {
  const stage = await openStage(await buildScene({ fixture: true, timing: timing(DURATION) }));
  try {
    assert.equal(networkGate(stage).passed, true);
    await stage.page.evaluate(() => fetch("http://example.test/leak").catch(() => {}));
    await new Promise((resolve) => setTimeout(resolve, 200));
    assert.equal(networkGate(stage).passed, false);
  } finally {
    await stage.close();
  }
});

test("scene code cannot replace the clock hooks", async () => {
  const stage = await openStage(await buildScene({ fixture: true, timing: timing(DURATION) }));
  try {
    const result = await stage.page.evaluate(() => {
      try {
        window.__seek = null;
      } catch {
        // strict mode throws; either way the hook must survive
      }
      try {
        Object.defineProperty(window, "__seek", { value: null });
      } catch {
        return typeof window.__seek;
      }
      return "replaced";
    });
    assert.equal(result, "function");
  } finally {
    await stage.close();
  }
});

test("video passes a correct render and blocks wrong loudness and length", async () => {
  const dir = tmp();
  const stage = await openStage(await buildScene({ fixture: true, timing: timing(DURATION) }));
  try {
    const good = path.join(dir, "good.mp4");
    await exportVideo(stage, { audio: tone(path.join(dir, "a.wav"), DURATION), duration: DURATION, out: good });
    const passed = videoGate(good, DURATION);
    assert.equal(passed.passed, true, JSON.stringify(passed.detail));
    const quiet = path.join(dir, "quiet.mp4");
    const { execFileSync } = await import("node:child_process");
    execFileSync("ffmpeg", ["-y", "-v", "error", "-i", good, "-c:v", "copy", "-af", "volume=0.1", "-c:a", "aac", quiet]);
    assert.match(JSON.stringify(videoGate(quiet, DURATION).detail), /loudness/);
    assert.match(JSON.stringify(videoGate(good, DURATION + 1).detail), /duration/);
  } finally {
    await stage.close();
  }
});

// Scene writers mistake a component's `time` for a start time. There is only one clock, so the
// component can follow it instead of taking the whole scene down.
const components = (clock) =>
  `import { C, Draw, Pop, Show, T, Title, Write, useKeys, useP } from "@engine/components";
import { motion } from "framer-motion";
export default function Scene({ time }) {
  const p = useP(${clock}, 0.1, 0.5);
  const k = useKeys(${clock}, [[0, 0], [0.6, 1]]);
  return (<g>
    <Title time={${clock}} at={0.1} name="One core" tag="and users" />
    <Write time={${clock}} at={0.2} text="Words" y={620} />
    <Draw time={${clock}} at={0.2} d="M 300 700 h 300" color={C.blue} />
    <Show time={${clock}} from={0.3}><T y={900}>Shown</T></Show>
    <Pop time={${clock}} at={0.4}><T y={1100}>Popped</T></Pop>
    <motion.rect x={300} y={1200} width={90} height={90} fill={C.blue} style={{ opacity: p }} />
    <motion.rect x={500} y={1200} width={90} height={90} fill={C.teal} style={{ opacity: k }} />
  </g>);
}
`;

test("a component given a number as time follows the clock", async () => {
  const frames = {};
  for (const clock of ["time", "0.1"]) {
    const stage = await openStage(
      await buildScene({ files: { "Scene.jsx": components(clock) }, timing: timing(DURATION) }),
    );
    try {
      frames[clock] = await stills(stage, [0.15, 0.5, 0.9]);
    } finally {
      await stage.close();
    }
  }
  assert.deepEqual(frames["0.1"], frames.time);
});

test("a scene that transforms a plain number is told what to pass", async () => {
  const source = `import { useTransform } from "framer-motion";
export default function Scene() {
  useTransform(0.5, (t) => t);
  return <g />;
}
`;
  await assert.rejects(async () => {
    const stage = await openStage(await buildScene({ files: { "Scene.jsx": source }, timing: timing(DURATION) }));
    await stage.close();
  }, /useTransform needs a motion value such as `time`/);
});

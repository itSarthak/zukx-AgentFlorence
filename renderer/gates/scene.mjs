// Runs the scene gates in order, on a stage whose clock the service drives frame by frame.
import { createMeasurer } from "./measure.mjs";
import { determinismGate } from "./determinism.mjs";
import { layoutProblems } from "./layout.mjs";
import { networkGate } from "./network.mjs";
import { numberProblems } from "./numbers.mjs";

const MAX_PROBLEMS = 8;

export async function stageGates(stage, { duration, fps, frames, allowedNumbers }) {
  const found = { layout: new Map(), numbers: new Map() };
  let failingFrame = null;
  let measured = 0;
  const measure = await createMeasurer(stage.page);
  for (let frame = 0; frame < frames; frame++) {
    await stage.seek(frame / fps);
    const boxes = await measure();
    measured++;
    for (const [gate, problems] of [
      ["layout", layoutProblems(boxes)],
      ["numbers", numberProblems(boxes, allowedNumbers)],
    ]) {
      for (const problem of problems) {
        if (found[gate].has(problem.message)) continue;
        found[gate].set(problem.message, { ...problem, frame, time: Number((frame / fps).toFixed(2)) });
        if (gate === "layout" && failingFrame === null) failingFrame = Buffer.from(await stage.screenshot());
      }
    }
  }
  const gates = ["layout", "numbers"].map((gate) => ({
    gate,
    // A measurement that did not happen is a failure, not a pass.
    passed: found[gate].size === 0 && measured === frames && frames > 0,
    detail: { problems: [...found[gate].values()].slice(0, MAX_PROBLEMS), frames: measured },
  }));
  const samples = Array.from({ length: 8 }, (_, i) => Math.min(duration - 1 / fps, (i + 0.5) * (duration / 8)));
  gates.push(await determinismGate(stage, samples));
  gates.push(networkGate(stage));
  return { gates, failingFrame };
}

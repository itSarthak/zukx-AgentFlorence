import type { Branch, Run } from "../../api/client";

const metrics = (cost: string | null, incomplete = false) => ({
  calls: 1,
  cost_usd: { value: cost, incomplete },
  input_tokens: { value: 100, incomplete },
  cache_read_tokens: { value: 0, incomplete },
  cache_write_tokens: { value: 0, incomplete },
  output_tokens: { value: 40, incomplete },
  reasoning_tokens: { value: 0, incomplete },
  total_tokens: { value: 140, incomplete },
});

export const line = {
  text: "A free core is shared.",
  diagram_change: "the square splits",
  appears: "eight blocks",
  leaves: "the label",
  carries_over: "the outline",
  colour_roles: { primary: "square" },
  readout: "one core",
};

export function branch(over: Partial<Branch> = {}): Branch {
  return {
    id: "b1",
    kind: "branch",
    model: "fake-writer-good",
    repetition: 1,
    status: "waiting",
    stop_reason: null,
    blocked_call_id: null,
    rating: null,
    rating_note: null,
    pauses: [],
    video: null,
    gates: [],
    findings: [],
    steps: [{ step: "angles", status: "succeeded", attempts: 1, latency_ms: 1200, ...metrics("0.002") }],
    totals: { latency_ms: 1200, ...metrics("0.002") },
    ...over,
  };
}

export const run = (b: Branch): Run => ({ id: "r1", title: "Cores", status: b.status, mode: "single", branches: [b] });

export const anglePause = {
  id: "p1",
  kind: "angle" as const,
  status: "open",
  input_hash: "h1",
  reason: null,
  payload: { angles: [{ title: "Shared cores", idea: "A free core is shared." }, { title: "Slow requests", idea: "One second becomes ten." }] },
};

export const approvalPause = {
  id: "p2",
  kind: "approval" as const,
  status: "open",
  input_hash: "h2",
  reason: null,
  payload: {
    plan: { lines: [line] },
    plan_version: 1,
    word_count: 5,
    warnings: ["the script has 5 words"],
    theme: "manim-style-ui",
    voice: { provider: "fake", voice_id: "default" },
  },
};

export { metrics };

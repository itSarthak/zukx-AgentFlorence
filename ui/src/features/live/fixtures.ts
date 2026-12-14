import type { Graph, LiveItem } from "../../api/client";

const node = (id: string, kind = "step", rerunnable = true) => ({ id, kind, rerunnable });

export const graph: Graph = {
  nodes: [node("ingest"), node("angles"), node("angle_pause", "pause"), node("plan")],
  edges: [
    { source: "__start__", target: "ingest", conditional: true },
    { source: "ingest", target: "angles", conditional: false },
    { source: "angles", target: "angle_pause", conditional: false },
    { source: "angle_pause", target: "plan", conditional: false },
    { source: "plan", target: "__end__", conditional: false },
  ],
};

const at = (s: number) => `2026-01-01T00:00:${String(s).padStart(2, "0")}.000000+00:00`;

const step = (node: string, status: string, start: number, end: number | null): LiveItem => ({
  type: "step",
  id: `step:${node}`,
  node,
  status,
  ordinal: 1,
  error: null,
  at: at(start),
  ended_at: end === null ? null : at(end),
});

export const items: LiveItem[] = [
  step("ingest", "succeeded", 1, 2),
  step("angles", "succeeded", 3, 8),
  {
    type: "call",
    id: "call:c1",
    call_id: "c1",
    node: "angles",
    kind: "llm",
    model: "fake-writer-good",
    status: "succeeded",
    at: at(4),
    ended_at: at(6),
    latency_ms: 2000,
    cost_usd: { value: "0.001", incomplete: false },
    error: null,
    media: [],
    output: {
      content: "Three angles on shared cores",
      tool_calls: [{ id: "t1", name: "submit_scene", input: { files: {} } }],
    },
  },
  step("angle_pause", "waiting", 9, 9),
];

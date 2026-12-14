/** The same commands the Python client sends. Every change carries the required header. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly correlationId: string,
  ) {
    super(message);
  }
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const change = method !== "GET";
  const response = await fetch(path, {
    method,
    headers: change
      ? { "Content-Type": "application/json", "X-AgentFlorence-Client": "web" }
      : {},
    body: change ? JSON.stringify(body ?? {}) : undefined,
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      problem.code ?? "http_error",
      problem.message ?? response.statusText,
      problem.correlation_id ?? "",
    );
  }
  return (await response.json()) as T;
}

export type Metric = { value: number | string | null; incomplete: boolean };
export type Metrics = {
  calls: number;
  latency_ms: number;
  cost_usd: Metric;
  input_tokens: Metric;
  cache_read_tokens: Metric;
  cache_write_tokens: Metric;
  output_tokens: Metric;
  reasoning_tokens: Metric;
  total_tokens: Metric;
};
export type Step = Metrics & { step: string; status: string; attempts: number };
export type PlanLine = {
  text: string;
  diagram_change: string;
  appears: string;
  leaves: string;
  carries_over: string;
  colour_roles: Record<string, string>;
  readout: string;
};
export type Plan = { lines: PlanLine[] };
export type Voice = {
  provider: string;
  voice_id: string;
  model?: string | null;
  pace?: number | null;
  stability?: number | null;
  other?: Record<string, number | boolean | string>;
};
export type Pause = {
  id: string;
  kind: "angle" | "research" | "approval";
  status: string;
  input_hash: string;
  reason: string | null;
  payload: {
    angles?: { title: string; idea: string }[];
    plan?: Plan;
    plan_version?: number;
    word_count?: number;
    warnings?: string[];
    theme?: string;
    voice?: Voice;
  };
};
export type Gate = { gate: string; step: string; passed: boolean; problems: string[]; frame: string | null };
export type Finding = {
  round: number;
  severity: "major" | "minor";
  text: string;
  frame: number | null;
  resolved: boolean;
};
export type Branch = {
  id: string;
  kind: string;
  model: string;
  repetition: number;
  status: string;
  stop_reason: string | null;
  blocked_call_id: string | null;
  rating: number | null;
  rating_note: string | null;
  pauses: Pause[];
  video: { hash: string } | null;
  steps: Step[];
  totals: Metrics;
  gates: Gate[];
  findings: Finding[];
  forked_from?: { branch_id: string; step: string } | null;
};
export type Run = { id: string; title: string; status: string; mode: string; branches: Branch[] };
export type RunRow = { id: string; title: string; status: string; created_at: string };
export type Model = { id: string; provider?: string; ready: boolean; reason?: string };
export type WorkingLimits = {
  max_cost_usd: string | number;
  max_turns: number;
  max_minutes: number;
  review_rounds: number;
  gate_retries: number;
};
type JsonSchemaField = {
  enum?: string[];
  properties?: Record<string, JsonSchemaField>;
  minimum?: number;
  exclusiveMinimum?: number;
  maximum?: number;
};
export type Control = { supported: boolean; reason?: string | null };
export type ModelControls = {
  controls: Record<string, Control>;
  effort_levels: string[];
  max_output_tokens: number;
};
export type VoiceControls = {
  default_model: string;
  requires_voice_id: boolean;
  controls: Record<string, Control & { min: number; max: number }>;
  models: Record<string, { settings: string[]; reasons: string[] }>;
};
export type ConfigSchema = {
  schema?: JsonSchemaField & { $defs: Record<string, JsonSchemaField> };
  defaults: { limits: WorkingLimits; shared_limits: WorkingLimits };
  models?: Record<string, ModelControls>;
  voices?: Record<string, VoiceControls>;
  reviewer?: string;
  provider_mode?: string;
  availability?: { comparison?: string; research?: string };
};
export type Preflight = { ready: boolean; errors: string[]; degradations: string[] };
export type Theme = { name: string; version: string; ready: boolean };

export type HistoryRow = RunRow & {
  models: string[];
  voice: string;
  totals: Metrics;
  total_time_ms: number;
  active_time_ms: number;
  videos: { branch_id: string; model: string; rating: number | null }[];
};
export type Media = { role: "audio" | "video" | "still"; artifact: string };
export type TraceCall = {
  id: string;
  kind: string;
  requested_model: string;
  status: string;
  latency_ms: number | null;
  error: unknown;
  input: unknown;
  output: unknown;
  media: Media[];
  cost_usd: Metric;
};
export type TraceAttempt = {
  id: string;
  step: string;
  ordinal: number;
  status: string;
  latency_ms: number | null;
  error: { message: string } | null;
  gates: { gate: string; passed: boolean }[];
  findings: { severity: string; text: string; resolved: boolean }[];
  calls: TraceCall[];
};
export type Trace = {
  run: { id: string; title: string };
  branches: {
    id: string;
    model: string;
    status: string;
    times: Record<string, number>;
    attempts: TraceAttempt[];
  }[];
};

export type GraphNode = { id: string; kind: string; rerunnable: boolean };
export type GraphEdge = { source: string; target: string; conditional: boolean };
export type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

type Happened = { id: string; node: string; at: string };
export type StepItem = Happened & {
  type: "step";
  status: string;
  ordinal: number;
  error: string | null;
  ended_at: string | null;
};
export type CallItem = Happened & {
  type: "call";
  call_id: string;
  kind: string;
  model: string;
  status: string;
  ended_at: string | null;
  latency_ms: number | null;
  cost_usd: Metric;
  error: unknown;
  output: unknown;
  input?: unknown;
  media: Media[];
};
export type GateItem = Happened & { type: "gate"; gate: string; passed: boolean; problems: string[] };
export type DecisionItem = Happened & { type: "decision"; client: string; edits: unknown };
export type LiveItem = StepItem | CallItem | GateItem | DecisionItem;

export const artifactUrl = (hash: string) => `/api/artifacts/${hash}`;

export const api = {
  models: () => request<Model[]>("GET", "/api/models"),
  configSchema: () => request<ConfigSchema>("GET", "/api/config/schema"),
  preflight: (config: Record<string, unknown>) => request<Preflight>("POST", "/api/preflight", config),
  themes: () => request<Theme[]>("GET", "/api/themes"),
  runs: () => request<HistoryRow[]>("GET", "/api/runs"),
  trace: (id: string) => request<Trace>("GET", `/api/runs/${id}/trace`),
  inspect: (id: string) => request<Run>("GET", `/api/runs/${id}`),
  graph: () => request<Graph>("GET", "/api/graph"),
  call: (id: string) => request<{ input: unknown; output: unknown }>("GET", `/api/calls/${id}`),
  rerun: (branchId: string, step: string) =>
    request<{ run_id: string; branch_id: string }>("POST", `/api/branches/${branchId}/rerun`, {
      from_step: step,
    }),
  start: (article: string, config: Record<string, unknown>) =>
    request<{ id: string }>("POST", "/api/runs", { article, config }),
  decide: (pause: Pause, decision: string, edits: Record<string, unknown>) =>
    request("POST", `/api/pauses/${pause.id}/decision`, {
      input_hash: pause.input_hash,
      decision,
      edits,
    }),
  cancel: (branchId: string) => request("POST", `/api/branches/${branchId}/cancel`),
  resume: (branchId: string) => request("POST", `/api/branches/${branchId}/resume`),
  authorizeRetry: (callId: string) => request("POST", `/api/calls/${callId}/retry`),
  rate: (branchId: string, rating: number, note: string) =>
    request("PUT", `/api/branches/${branchId}/rating`, { rating, note }),
};

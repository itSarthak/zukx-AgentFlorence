/** Pure views over the feed. Live and replay draw from the same items, so they cannot differ. */
import type { LiveItem } from "../../api/client";

const RANK = { step: 0, call: 1, gate: 2, decision: 3 };

const byTime = (a: LiveItem, b: LiveItem) =>
  a.at.localeCompare(b.at) || RANK[a.type] - RANK[b.type] || a.id.localeCompare(b.id);

export function merge(current: LiveItem[], incoming: LiveItem[]): LiveItem[] {
  const found = new Map(current.map((item) => [item.id, item]));
  for (const item of incoming) found.set(item.id, item);
  return [...found.values()].sort(byTime);
}

/** A node entered more than once, after a rejected narration, shows its latest entry. */
export function nodeStates(items: LiveItem[]): Record<string, string> {
  const states: Record<string, string> = {};
  for (const item of items) if (item.type === "step") states[item.node] = item.status;
  return states;
}

type Moment = { at: string; id: string; end: boolean };

/** Every point at which something changed, oldest first. */
export function moments(items: LiveItem[]): Moment[] {
  const found: Moment[] = [];
  for (const item of items) {
    found.push({ at: item.at, id: item.id, end: false });
    if (item.type !== "step" && item.type !== "call") continue;
    // A pause "ends" when it starts waiting, and a reused node did no work: neither is a change.
    if (item.ended_at && item.status !== "waiting" && item.status !== "reused") {
      found.push({ at: item.ended_at, id: item.id, end: true });
    }
  }
  return found.sort((a, b) => a.at.localeCompare(b.at) || Number(a.end) - Number(b.end));
}

/** The feed as it was after the first `cursor` moments. */
export function viewAt(items: LiveItem[], cursor: number): LiveItem[] {
  const all = moments(items);
  const passed = all.slice(0, cursor);
  const started = new Set(passed.map((m) => m.id));
  const ended = new Set(passed.filter((m) => m.end).map((m) => m.id));
  const ends = new Set(all.filter((m) => m.end).map((m) => m.id));
  return items
    .filter((item) => started.has(item.id))
    .map((item) => {
      if (!ends.has(item.id) || ended.has(item.id)) return item;
      if (item.type === "call") return { ...item, status: "running", output: null, error: null, media: [], latency_ms: null };
      if (item.type === "step") {
        return { ...item, status: item.node.endsWith("_pause") ? "waiting" : "running", error: null };
      }
      return item;
    });
}

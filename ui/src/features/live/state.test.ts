import { describe, expect, it } from "vitest";

import { items } from "./fixtures";
import { merge, moments, nodeStates, viewAt } from "./state";

describe("live state", () => {
  it("replaces an item that changed and keeps time order", () => {
    const running = { ...items[0]!, status: "running" } as (typeof items)[number];
    const merged = merge(merge([], [items[1]!, running]), [items[0]!]);
    expect(merged.map((i) => i.id)).toEqual(["step:ingest", "step:angles"]);
    expect(nodeStates(merged).ingest).toBe("succeeded");
  });

  it("takes each node's state from its latest entry", () => {
    expect(nodeStates(items)).toEqual({ ingest: "succeeded", angles: "succeeded", angle_pause: "waiting" });
  });

  it("replays one moment at a time, hiding what had not happened yet", () => {
    // ingest starts and ends, angles starts, the call starts and ends, angles ends, the pause.
    expect(moments(items)).toHaveLength(7);
    expect(viewAt(items, 0)).toEqual([]);
    expect(nodeStates(viewAt(items, 1))).toEqual({ ingest: "running" });
    const calling = viewAt(items, 4);
    expect(nodeStates(calling)).toEqual({ ingest: "succeeded", angles: "running" });
    expect(calling.find((i) => i.type === "call")).toMatchObject({ status: "running", output: null });
    expect(viewAt(items, 7)).toEqual(items);
  });
});

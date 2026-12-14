import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import type { Graph } from "../../api/client";
import { StateGraph } from "./StateGraph";

afterEach(cleanup);

const nodes = ["a", "b", "c"].map((id) => ({ id, kind: "step", rerunnable: true }));
const edge = (source: string, target: string, conditional = false) => ({ source, target, conditional });
const graph: Graph = {
  nodes,
  edges: [edge("__start__", "a"), edge("a", "b"), edge("b", "c"), edge("c", "__end__"),
    edge("__start__", "c", true), edge("c", "b", true)],
};

const lit = (states: Record<string, string>, again: string[] = []) =>
  [...render(<StateGraph graph={graph} states={states} again={again} selected={null} onSelect={() => {}} />)
    .container.querySelectorAll("path.taken")].map((p) => p.getAttribute("data-edge"));

it("lights only the edges the run went through", () => {
  const done = { a: "succeeded", b: "succeeded", c: "succeeded" };
  expect(lit(done)).toEqual(["__start__-a", "a-b", "b-c", "c-__end__"]);
});

it("lights a jump back once its target has been entered again", () => {
  const states = { a: "succeeded", b: "waiting", c: "succeeded" };
  expect(lit(states, ["b"])).toContain("c-b");
});

import { MantineProvider } from "@mantine/core";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { branch, run } from "../run/fixtures";
import { RunPage } from "../run/RunPage";
import { graph, items } from "./fixtures";

let posted: { path: string; body: unknown }[];
let current = run(branch({ status: "delivered" }));
let refusal = "";

beforeEach(() => {
  posted = [];
  refusal = "";
  current = run(branch({ status: "delivered" }));
  window.location.hash = "#run=r1";
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const reply = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
    if (init.method === "POST" && refusal) {
      return new Response(JSON.stringify({ message: refusal }), { status: 409 });
    }
    if (init.method === "POST") {
      posted.push({ path, body: JSON.parse(String(init.body)) });
      current = { ...current, branches: [...current.branches, branch({ id: "b2", repetition: 2, status: "queued" })] };
      return reply({ run_id: "r1", branch_id: "b2" });
    }
    if (path === "/api/graph") return reply(graph);
    if (path === "/api/runs/r1") return reply(current);
    if (path.startsWith("/api/branches/b1/live")) {
      return new Response(items.map((i) => `event: item\ndata: ${JSON.stringify(i)}\n\n`).join(""));
    }
    if (path.startsWith("/api/branches/")) return new Response("");
    if (path === "/api/calls/c1") return reply({ input: { system: "You propose angles" }, output: {} });
    return reply([]);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = () =>
  render(
    <MantineProvider>
      <RunPage />
    </MantineProvider>,
  );

describe("live run screen", () => {
  it("draws the graph with each node's state", async () => {
    show();
    expect(await screen.findByRole("button", { name: "angles: succeeded" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "angle_pause: waiting" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "plan: pending" })).toBeTruthy();
  });

  it("shows what was generated, the tools called, and the full input on demand", async () => {
    show();
    const user = userEvent.setup();
    expect(await screen.findByText("Three angles on shared cores")).toBeTruthy();
    expect(screen.getByText("submit_scene")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Show full input" }));
    expect(await screen.findByText(/You propose angles/)).toBeTruthy();
  });

  it("replays from a chosen step without calling anything", async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "angles: succeeded" }));
    await user.click(screen.getByRole("button", { name: "Play from here" }));
    // At once, not after the first tick.
    expect(screen.getByRole("button", { name: "angles: running" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "angle_pause: pending" })).toBeTruthy();
    expect(screen.queryByText("Three angles on shared cores")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Back to live" }));
    expect(await screen.findByRole("button", { name: "angle_pause: waiting" })).toBeTruthy();
    expect(posted).toEqual([]);
  });

  it("re-runs from a step after confirming, then shows the new branch", async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "angles: succeeded" }));
    await user.click(screen.getByRole("button", { name: "Re-run from this step" }));
    await user.click(await screen.findByRole("button", { name: "Start re-run" }));
    await waitFor(() => expect(posted).toEqual([{ path: "/api/branches/b1/rerun", body: { from_step: "angles" } }]));
    await waitFor(() => expect(window.location.hash).toBe("#run=r1&branch=b2"));
    expect(await screen.findByRole("button", { name: "angles: pending" })).toBeTruthy();
  });

  it("keeps the dialog open and says why a re-run was refused", async () => {
    refusal = "wait for the branch to stop";
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "angles: succeeded" }));
    await user.click(screen.getByRole("button", { name: "Re-run from this step" }));
    await user.click(await screen.findByRole("button", { name: "Start re-run" }));
    expect(await screen.findByText("wait for the branch to stop")).toBeTruthy();
    // Longer than the dialog's closing animation, so a dialog that is closing is gone by now.
    await new Promise((done) => setTimeout(done, 600));
    expect(screen.getByRole("button", { name: "Start re-run" })).toBeTruthy();
  });

  it("will not re-run a step the branch has not reached", async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "plan: pending" }));
    expect((screen.getByRole("button", { name: "Re-run from this step" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

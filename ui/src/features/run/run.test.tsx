import { MantineProvider } from "@mantine/core";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { anglePause, approvalPause, branch, metrics, run } from "./fixtures";
import { RunPage } from "./RunPage";

type Sent = { method: string; path: string; body: unknown; headers: Record<string, string> };

let sent: Sent[];
let current = run(branch());

beforeEach(() => {
  sent = [];
  window.location.hash = "";
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    sent.push({
      method,
      path,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
    });
    const reply = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
    if (path === "/api/config/schema") return reply({
      defaults: { limits: { max_cost_usd: "5", max_turns: 40, max_minutes: 30 } },
      voices: { fake: { default_model: "fake", controls: {}, models: { fake: { reasons: [], settings: [] } } } },
    });
    if (path === "/api/branches/b1/cancel") current = run(branch({ status: "cancelled" }));
    if (path === "/api/models") return reply([{ id: "fake-writer-good", ready: true }]);
    if (path === "/api/preflight") return reply({ ready: true, errors: [], degradations: [] });
    if (path === "/api/themes") return reply([{ name: "manim-style-ui", version: "v1", ready: true }]);
    if (path === "/api/runs" && method === "GET") return reply([]);
    if (path === "/api/runs") return reply({ id: "r1" });
    if (path === "/api/runs/r1") return reply(current);
    return reply({ status: "accepted" });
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
const changes = () => sent.filter((s) => s.method !== "GET");
const open = () => {
  window.location.hash = "#run=r1";
  show();
};

describe("run screens", () => {
  it("starts a run from the form with the required header", async () => {
    current = run(branch({ status: "queued" }));
    show();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Article"), "One idea.");
    await user.type(screen.getByLabelText("Maximum model turns"), "12");
    await user.click(screen.getByRole("button", { name: "Start from the first step" }));
    await waitFor(() => expect(changes()).toHaveLength(2));
    expect(changes()[0]?.path).toBe("/api/preflight");
    expect(changes()[1]).toMatchObject({
      method: "POST",
      path: "/api/runs",
      body: { article: "One idea.", config: { models: ["fake-writer-good"], mode: "single", limits: { max_turns: 12 } } },
      headers: { "X-AgentFlorence-Client": "web" },
    });
  });

  it("uses the same branch control and retry endpoints as the notebook", async () => {
    current = run(branch({ status: "blocked_unknown_call", blocked_call_id: "c1" }));
    open();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Authorize retry" }));
    await waitFor(() => expect(changes()[0]?.path).toBe("/api/calls/c1/retry"));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(changes()[1]?.path).toBe("/api/branches/b1/cancel"));
    await user.click(await screen.findByRole("button", { name: "Resume" }));
    await waitFor(() => expect(changes()[2]?.path).toBe("/api/branches/b1/resume"));
  });

  it("picks an angle against the hash that was shown", async () => {
    current = run(branch({ pauses: [anglePause] }));
    open();
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/Slow requests/));
    await user.click(screen.getByRole("button", { name: "Use this angle" }));
    await waitFor(() => expect(changes()).toHaveLength(1));
    expect(changes()[0]).toMatchObject({
      path: "/api/pauses/p1/decision",
      body: { input_hash: "h1", decision: "choose", edits: { index: 1 } },
    });
  });

  it("sends an edited angle as text", async () => {
    current = run(branch({ pauses: [anglePause] }));
    open();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Or write your own"), "My angle");
    await user.click(screen.getByRole("button", { name: "Use this angle" }));
    await waitFor(() => expect(changes()[0]?.body).toMatchObject({ edits: { text: "My angle" } }));
  });

  it("edits the script, picks theme and voice, and approves", async () => {
    current = run(branch({ pauses: [approvalPause] }));
    open();
    const user = userEvent.setup();
    expect(await screen.findByText(/the script has 5 words/)).toBeTruthy();
    const first = screen.getByLabelText("Line 1");
    await user.clear(first);
    await user.type(first, "New words.");
    expect(screen.getByLabelText("Theme")).toBeTruthy();
    expect(await screen.findByLabelText("Voice provider")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(changes()).toHaveLength(1));
    expect(changes()[0]?.body).toMatchObject({
      input_hash: "h2",
      decision: "approve",
      edits: { plan: { lines: [{ text: "New words.", readout: "one core" }] }, theme: "manim-style-ui" },
    });
  });

  it("plays the video, shows step metrics and records a rating", async () => {
    current = run(
      branch({
        status: "delivered",
        video: { hash: "abc" },
        steps: [
          { step: "render", status: "succeeded", attempts: 1, latency_ms: 4000, ...metrics("0") },
          { step: "plan", status: "succeeded", attempts: 1, latency_ms: 900, ...metrics(null, true) },
        ],
      }),
    );
    open();
    const user = userEvent.setup();
    const video = await screen.findByLabelText("Delivered video");
    expect(video.getAttribute("src")).toBe("/api/artifacts/abc");
    const table = screen.getByRole("table");
    expect(within(table).getByText("render")).toBeTruthy();
    expect(within(table).getByText("unknown")).toBeTruthy();
    await user.click(screen.getByLabelText("Rating 4"));
    await user.type(screen.getByLabelText("Note"), "clear");
    await user.click(screen.getByRole("button", { name: "Save rating" }));
    await waitFor(() => expect(changes()).toHaveLength(1));
    expect(changes()[0]).toMatchObject({
      method: "PUT",
      path: "/api/branches/b1/rating",
      body: { rating: 4, note: "clear" },
    });
  });

  it("shows why a branch stopped", async () => {
    current = run(branch({ status: "failed", stop_reason: "gates still failing: layout" }));
    open();
    expect(await screen.findByText(/gates still failing: layout/)).toBeTruthy();
  });

  it("shows gate results, the failing frame and unresolved findings", async () => {
    current = run(
      branch({
        status: "delivered",
        video: { hash: "abc" },
        gates: [
          { gate: "layout", step: "scene", passed: false, problems: ["text is outside x 80-1000"], frame: "f1" },
          { gate: "layout", step: "scene", passed: true, problems: [], frame: null },
        ],
        findings: [
          { round: 1, severity: "major", text: "the diagram is crowded", frame: 30, resolved: false },
          { round: 1, severity: "minor", text: "fixed already", frame: null, resolved: true },
        ],
      }),
    );
    open();
    expect(await screen.findByText(/text is outside x 80-1000/)).toBeTruthy();
    expect(screen.getByAltText("Frame that failed the layout gate").getAttribute("src")).toBe("/api/artifacts/f1");
    expect(screen.getByText(/the diagram is crowded/)).toBeTruthy();
    expect(screen.queryByText(/fixed already/)).toBeNull();
    expect(screen.getByText("layout: passed")).toBeTruthy();
  });
});

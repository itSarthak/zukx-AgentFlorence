import { MantineProvider } from "@mantine/core";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { metrics } from "../run/fixtures";
import { HistoryPage } from "./HistoryPage";
import { TracePage } from "./TracePage";

const rows = [
  {
    id: "r1",
    title: "Cores",
    created_at: "2026-12-13T06:00:00+00:00",
    status: "delivered",
    models: ["fake-writer-good"],
    voice: "fake",
    totals: { ...metrics("0.012"), latency_ms: 0 },
    total_time_ms: 90000,
    active_time_ms: 45000,
    videos: [{ branch_id: "b1", model: "fake-writer-good", rating: 4 }],
  },
  {
    id: "r2",
    title: "Unmeasured",
    created_at: "2026-12-12T06:00:00+00:00",
    status: "failed",
    models: ["fake-writer-good"],
    voice: "fake",
    totals: { ...metrics(null, true), latency_ms: 0 },
    total_time_ms: 1000,
    active_time_ms: 1000,
    videos: [],
  },
];

const trace = {
  run: { id: "r1", title: "Cores" },
  branches: [
    {
      id: "b1",
      model: "fake-writer-good",
      kind: "branch",
      status: "delivered",
      times: {},
      pauses: [],
      attempts: [
        {
          id: "a1",
          step: "narration",
          ordinal: 1,
          status: "succeeded",
          latency_ms: 200,
          error: null,
          gates: [],
          findings: [],
          calls: [
            {
              id: "c1",
              kind: "tts",
              provider: "fake",
              requested_model: "fake",
              status: "succeeded",
              latency_ms: 12,
              error: null,
              input: { text: "Spoken words." },
              output: { characters: 13 },
              media: [{ role: "audio", artifact: "aud" }],
              usage: [],
              cost_usd: { value: "0.001", incomplete: false },
            },
          ],
        },
        {
          id: "a2",
          step: "scene",
          ordinal: 1,
          status: "failed",
          latency_ms: 50,
          error: { type: "Error", message: "gates still failing" },
          gates: [],
          findings: [],
          calls: [],
        },
      ],
    },
  ],
};

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("fetch", async (path: string) => {
    const data = path === "/api/runs" ? rows : trace;
    return new Response(JSON.stringify(data), { status: 200 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = (ui: React.ReactElement) => render(<MantineProvider>{ui}</MantineProvider>);

describe("history", () => {
  it("shows one row per run, with unknown figures as unknown", async () => {
    show(<HistoryPage />);
    const cores = (await screen.findByText("Cores")).closest("tr") as HTMLElement;
    expect(within(cores).getByText("$0.012")).toBeTruthy();
    expect(within(cores).getByText("fake-writer-good: 4/5")).toBeTruthy();
    expect(within(cores).getByText("45.0 s")).toBeTruthy();
    const other = screen.getByText("Unmeasured").closest("tr") as HTMLElement;
    expect(within(other).getAllByText("unknown").length).toBeGreaterThan(0);
  });

  it("opens the trace when a row is clicked and offers the exports", async () => {
    show(<HistoryPage />);
    const user = userEvent.setup();
    expect((await screen.findByRole("link", { name: "Export CSV" })).getAttribute("href")).toBe(
      "/api/history.csv",
    );
    await user.click(await screen.findByText("Cores"));
    expect(window.location.hash).toBe("#trace=r1");
  });

  it("shows steps, calls, inputs, media and errors", async () => {
    show(<TracePage runId="r1" />);
    const user = userEvent.setup();
    expect(await screen.findByText(/gates still failing/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /narration/ }));
    expect(screen.getByText(/Spoken words\./)).toBeTruthy();
    expect(screen.getByLabelText("audio of tts").getAttribute("src")).toBe("/api/artifacts/aud");
    expect(screen.getByRole("link", { name: "Export JSON" }).getAttribute("href")).toBe(
      "/api/runs/r1/export.json",
    );
  });
});

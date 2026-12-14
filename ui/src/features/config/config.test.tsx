import { MantineProvider } from "@mantine/core";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { StartForm } from "../run/StartForm";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("shows why DeepSeek temperature is unavailable", async () => {
  vi.stubGlobal("fetch", vi.fn((path: string) => Promise.resolve({
    ok: true,
    json: () => Promise.resolve(path.endsWith("/models")
      ? [{ id: "deepseek-flash", ready: true }]
      : path.endsWith("/themes") ? [] : {
        schema: { $defs: {}, properties: {} },
        defaults: { limits: {}, shared_limits: {} },
        reviewer: "claude-sonnet-5-5",
        models: { "deepseek-flash": { controls: {
          temperature: { supported: false, reason: "Setting temperature disables DeepSeek thinking." },
        } } },
        voices: {},
      }),
  })));
  render(<MantineProvider><StartForm onStarted={() => {}} /></MantineProvider>);
  expect((await screen.findAllByText("Setting temperature disables DeepSeek thinking.")).length).toBeGreaterThan(0);
  expect((screen.getByLabelText("Temperature") as HTMLInputElement).disabled).toBe(true);
  expect((screen.getByLabelText("Shared-step model") as HTMLSelectElement).disabled).toBe(true);

});

test("shows server preflight rejections and never queues the run", async () => {
  const user = userEvent.setup();
  const fetch = vi.fn((path: string) => Promise.resolve({
    ok: true,
    json: () => Promise.resolve(path.endsWith("/models")
      ? [{ id: "fake-writer-good", ready: true }]
      : path.endsWith("/preflight")
        ? { ready: false, errors: ["Worker is missing ANTHROPIC_API_KEY"], degradations: [] }
        : { defaults: { limits: {}, shared_limits: {} } }),
  }));
  vi.stubGlobal("fetch", fetch);
  render(<MantineProvider><StartForm onStarted={() => {}} /></MantineProvider>);
  await screen.findAllByRole("option", { name: "fake-writer-good" });
  await user.type(screen.getByLabelText("Article"), "One idea.");
  await user.click(screen.getByRole("button", { name: "Start from the first step" }));
  expect(await screen.findByText("Worker is missing ANTHROPIC_API_KEY")).toBeTruthy();
  expect(fetch.mock.calls.some(([path]) => path === "/api/runs")).toBe(false);
});

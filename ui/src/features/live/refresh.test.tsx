import { MantineProvider } from "@mantine/core";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";

import { anglePause, branch, run } from "../run/fixtures";
import { RunPage } from "../run/RunPage";
import { graph, items } from "./fixtures";

class Events {
  static opened: Events[] = [];
  closed = false;
  private listeners: Record<string, (event: unknown) => void> = {};
  constructor(readonly url: string) {
    Events.opened.push(this);
  }
  addEventListener(type: string, listener: (event: unknown) => void) {
    this.listeners[type] = listener;
  }
  close() {
    this.closed = true;
  }
  emit(type: string) {
    this.listeners[type]?.({ data: "{}" });
  }
}

const reply = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
const show = () =>
  render(
    <MantineProvider>
      <RunPage />
    </MantineProvider>,
  );

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Events.opened = [];
});

it("ignores a slow answer about a run that is no longer on screen", async () => {
  let release = () => {};
  vi.stubGlobal("fetch", async (path: string) => {
    if (path === "/api/runs/r1") {
      await new Promise<void>((done) => (release = done));
      return reply({ ...run(branch()), title: "The old run" });
    }
    if (path === "/api/runs/r2") return reply({ ...run(branch()), id: "r2", title: "The new run" });
    return reply([]);
  });
  window.location.hash = "#run=r1";
  show();
  act(() => {
    window.location.hash = "#run=r2";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(await screen.findByText("The new run")).toBeTruthy();
  await act(async () => {
    release();
    await new Promise((done) => setTimeout(done, 20));
  });
  expect(screen.queryByText("The old run")).toBeNull();
  expect(screen.getByText("The new run")).toBeTruthy();
});

it("reopens the activity stream after a status change that leaves the status looking the same", async () => {
  vi.stubGlobal("EventSource", Events);
  vi.stubGlobal("fetch", async (path: string) =>
    path === "/api/runs/r1" ? reply(run(branch({ status: "waiting" }))) : reply([]),
  );
  window.location.hash = "#run=r1";
  show();
  const feeds = () => Events.opened.filter((e) => e.url === "/api/branches/b1/live");
  await waitFor(() => expect(feeds()).toHaveLength(1));
  act(() => feeds()[0]!.emit("end"));
  // Queued, run and waiting again before the run could be read in between.
  act(() => Events.opened.find((e) => e.url.startsWith("/api/events"))!.emit("status"));
  await waitFor(() => expect(feeds()).toHaveLength(2));
});

const go = (hash: string) =>
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });

it("does not bring back the old run when an action on it finishes late", async () => {
  let release = () => {};
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    if (init.method === "POST") {
      await new Promise<void>((done) => (release = done));
      return reply({ status: "accepted" });
    }
    if (path === "/api/runs/r1") return reply({ ...run(branch({ pauses: [anglePause] })), title: "The old run" });
    if (path === "/api/runs/r2") return reply({ ...run(branch()), id: "r2", title: "The new run" });
    return reply([]);
  });
  window.location.hash = "#run=r1";
  show();
  await userEvent.setup().click(await screen.findByRole("button", { name: "Use this angle" }));
  go("#run=r2");
  expect(await screen.findByText("The new run")).toBeTruthy();
  await act(async () => {
    release();
    await new Promise((done) => setTimeout(done, 20));
  });
  expect(screen.queryByText("The old run")).toBeNull();
  expect(screen.getByText("The new run")).toBeTruthy();
});

it("closes the re-run dialog when another branch is shown", async () => {
  const two = run(branch({ status: "delivered" }));
  two.branches.push(branch({ id: "b2", repetition: 2, status: "delivered" }));
  vi.stubGlobal("fetch", async (path: string) => {
    if (path === "/api/graph") return reply(graph);
    if (path === "/api/runs/r1") return reply(two);
    if (path.startsWith("/api/branches/")) {
      return new Response(items.map((i) => `event: item\ndata: ${JSON.stringify(i)}\n\n`).join(""));
    }
    return reply([]);
  });
  window.location.hash = "#run=r1&branch=b1";
  show();
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "angles: succeeded" }));
  await user.click(screen.getByRole("button", { name: "Re-run from this step" }));
  expect(await screen.findByRole("button", { name: "Start re-run" })).toBeTruthy();
  go("#run=r1&branch=b2");
  await waitFor(() => expect(screen.queryByRole("button", { name: "Start re-run" })).toBeNull());
});

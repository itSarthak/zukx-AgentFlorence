import { useCallback, useEffect, useRef, useState } from "react";

import { api, type Run } from "../../api/client";

/** The run, reloaded on every status event; polling covers a stream that cannot be opened.
 * `changes` counts the events, since the status can change and change back between two reads. */
export function useRun(runId: string | null) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState("");
  const [changes, setChanges] = useState(0);
  // Answers can arrive out of order, so each request is numbered and an older one is dropped.
  const asked = useRef(0);
  const applied = useRef(0);
  // A control may finish after another run is on screen, and ask for its own to be read again.
  const onScreen = useRef(runId);
  onScreen.current = runId;

  const reload = useCallback(async () => {
    if (!runId) return;
    const ticket = ++asked.current;
    const current = () => ticket > applied.current && runId === onScreen.current;
    try {
      const found = await api.inspect(runId);
      if (!current()) return;
      applied.current = ticket;
      setRun(found);
      setError("");
    } catch (problem) {
      if (!current()) return;
      applied.current = ticket;
      setError(String((problem as Error).message));
    }
  }, [runId]);

  useEffect(() => {
    // Nothing still on its way about another run may be shown.
    applied.current = asked.current;
    setRun(null);
    void reload();
    if (!runId) return;
    if (typeof EventSource === "undefined") {
      const timer = setInterval(() => void reload(), 3000);
      return () => clearInterval(timer);
    }
    const events = new EventSource(`/api/events?run=${runId}`);
    events.addEventListener("status", () => {
      setChanges((count) => count + 1);
      void reload();
    });
    return () => events.close();
  }, [runId, reload]);

  return { run, error, reload, changes };
}

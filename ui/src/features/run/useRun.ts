import { useCallback, useEffect, useState } from "react";

import { api, type Run } from "../../api/client";

/** The run, reloaded on every status event; polling covers a stream that cannot be opened. */
export function useRun(runId: string | null) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    if (!runId) return;
    try {
      setRun(await api.inspect(runId));
      setError("");
    } catch (problem) {
      setError(String((problem as Error).message));
    }
  }, [runId]);

  useEffect(() => {
    setRun(null);
    void reload();
    if (!runId) return;
    if (typeof EventSource === "undefined") {
      const timer = setInterval(() => void reload(), 3000);
      return () => clearInterval(timer);
    }
    const events = new EventSource(`/api/events?run=${runId}`);
    events.addEventListener("status", () => void reload());
    return () => events.close();
  }, [runId, reload]);

  return { run, error, reload };
}

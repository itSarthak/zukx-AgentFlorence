import { useState } from "react";

/** Runs a change once at a time and keeps its error where the control is. */
export function useAction(after: () => unknown) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const act = async (change: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await change();
      await after();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { act, busy, error };
}

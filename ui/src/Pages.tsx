import { useEffect, useState } from "react";

import { HistoryPage } from "./features/history/HistoryPage";
import { TracePage } from "./features/history/TracePage";
import { RunPage } from "./features/run/RunPage";

/** The address fragment names the screen, so a run or a trace can be bookmarked. */
export function Pages() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const follow = () => setHash(window.location.hash);
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  const params = new URLSearchParams(hash.slice(1));
  const traced = params.get("trace");
  if (traced) return <TracePage key={traced} runId={traced} />;
  if (params.has("history")) return <HistoryPage />;
  return <RunPage />;
}

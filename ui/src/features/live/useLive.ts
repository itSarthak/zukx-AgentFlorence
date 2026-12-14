import { useEffect, useState } from "react";

import type { LiveItem } from "../../api/client";
import { merge } from "./state";

const POLL_MS = 2000;

const parse = (text: string): LiveItem[] =>
  text
    .split("\n")
    .filter((line) => line.startsWith("data: "))
    .map((line) => JSON.parse(line.slice(6)) as LiveItem)
    .filter((item) => item.id);

/** What has happened on a branch, kept up to date. The server ends a stream once the branch is
 * idle; a new `revision` opens it again. */
export function useLive(branchId: string | undefined, revision: string) {
  const [feed, setFeed] = useState<{ branch?: string; items: LiveItem[] }>({ items: [] });

  useEffect(() => {
    if (!branchId) return;
    const add = (incoming: LiveItem[]) =>
      setFeed((now) => ({ branch: branchId, items: merge(now.branch === branchId ? now.items : [], incoming) }));
    const path = `/api/branches/${branchId}/live`;
    let closed = false;
    if (typeof EventSource === "undefined") {
      let reading = false;
      // One at a time, so a slow answer cannot overwrite a newer one.
      const read = () => {
        if (reading) return;
        reading = true;
        return fetch(`${path}?follow=false`)
          .then((response) => (response.ok ? response.text() : ""))
          .then((text) => {
            if (!closed) add(parse(text));
          })
          .catch(() => {})
          .finally(() => (reading = false));
      };
      void read();
      const timer = setInterval(() => void read(), POLL_MS);
      return () => {
        closed = true;
        clearInterval(timer);
      };
    }
    const events = new EventSource(path);
    events.addEventListener("item", (event) => add([JSON.parse((event as MessageEvent).data) as LiveItem]));
    events.addEventListener("end", () => events.close());
    return () => events.close();
  }, [branchId, revision]);

  return feed.branch === branchId ? feed.items : [];
}

import { Alert, Button, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type RunRow } from "../../api/client";
import { RunScreen } from "../live/RunScreen";
import { StartForm } from "./StartForm";
import { useRun } from "./useRun";

const fromHash = () => {
  const params = new URLSearchParams(window.location.hash.slice(1));
  return { run: params.get("run"), branch: params.get("branch") };
};

export function RunPage() {
  const [address, setAddress] = useState(fromHash);
  const { run, error, reload, changes } = useRun(address.run);
  const [recent, setRecent] = useState<RunRow[]>([]);

  useEffect(() => {
    if (address.run) return;
    api.runs().then((rows) => setRecent(Array.isArray(rows) ? rows : [])).catch(() => setRecent([]));
  }, [address.run]);

  useEffect(() => {
    const follow = () => setAddress(fromHash());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  const open = (runId: string | null, branch: string | null = null) => {
    window.location.hash = runId ? `run=${runId}${branch ? `&branch=${branch}` : ""}` : "";
    setAddress({ run: runId, branch });
  };

  if (!address.run) return <StartForm recent={recent} onStarted={(id) => open(id)} />;
  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{run?.title ?? "Run"}</Title>
        <Button variant="subtle" onClick={() => open(null)}>
          New run
        </Button>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      {!run && !error && <Loader />}
      {run && <Text c="dimmed">Status: {run.status}</Text>}
      {run && (
        <RunScreen
          key={run.id}
          run={run}
          changes={changes}
          branchId={address.branch}
          onBranch={(branch) => open(run.id, branch)}
          reload={reload}
        />
      )}
    </Stack>
  );
}

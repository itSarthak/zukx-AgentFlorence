import { Alert, Anchor, Button, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type RunRow } from "../../api/client";
import { BranchView } from "./BranchView";
import { StartForm } from "./StartForm";
import { useRun } from "./useRun";

const fromHash = () => new URLSearchParams(window.location.hash.slice(1)).get("run");

export function RunPage() {
  const [runId, setRunId] = useState(fromHash);
  const [recent, setRecent] = useState<RunRow[]>([]);
  const { run, error, reload } = useRun(runId);

  useEffect(() => {
    const follow = () => setRunId(fromHash());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);

  useEffect(() => {
    if (!runId) api.runs().then(setRecent).catch(() => setRecent([]));
  }, [runId]);

  const open = (id: string | null) => {
    window.location.hash = id ? `run=${id}` : "";
    setRunId(id);
  };

  if (!runId) {
    return (
      <Stack>
        <StartForm onStarted={open} />
        {recent.length > 0 && <Title order={4}>Recent runs</Title>}
        {recent.slice(0, 10).map((row) => (
          <Anchor key={row.id} href={`#run=${row.id}`}>
            {row.title} ({row.status})
          </Anchor>
        ))}
      </Stack>
    );
  }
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
      {run?.branches.map((branch) => <BranchView key={branch.id} branch={branch} onDone={reload} />)}
    </Stack>
  );
}

import { Alert, Badge, Button, Card, Group, Stack, Text } from "@mantine/core";

import { api, type Branch } from "../../api/client";
import { AnglePick } from "./AnglePick";
import { Approval } from "./Approval";
import { Checks } from "./Checks";
import { Delivered } from "./Delivered";
import { Metrics } from "./Metrics";
import { useAction } from "./useAction";

export function BranchView({ branch, onDone }: { branch: Branch; onDone: () => unknown }) {
  const { act, busy, error } = useAction(onDone);
  const pause = branch.status === "waiting" ? branch.pauses.find((p) => p.status === "open") : undefined;
  const canCancel = ["queued", "running", "waiting", "blocked_unknown_call"].includes(branch.status);
  const canResume = ["cancelled", "failed"].includes(branch.status);
  const blockedCall = branch.blocked_call_id;
  return (
    <Card withBorder>
      <Stack>
        <Group justify="space-between">
          <Text fw={600}>
            {branch.kind === "shared" ? "Shared steps" : branch.model} (repetition {branch.repetition})
          </Text>
          <Badge>{branch.status}</Badge>
        </Group>
        {branch.stop_reason && <Alert color="red">{branch.stop_reason}</Alert>}
        {blockedCall && (
          <Alert color="yellow">The previous request may have been billed. A retry can incur another charge.</Alert>
        )}
        {error && <Alert color="red">{error}</Alert>}
        {(canCancel || canResume || blockedCall) && (
          <Group>
            {canCancel && <Button variant="default" disabled={busy} onClick={() => void act(() => api.cancel(branch.id))}>Cancel</Button>}
            {canResume && <Button disabled={busy} onClick={() => void act(() => api.resume(branch.id))}>Resume</Button>}
            {blockedCall && <Button disabled={busy} onClick={() => void act(() => api.authorizeRetry(blockedCall))}>Authorize retry</Button>}
          </Group>
        )}
        {pause?.kind === "angle" && <AnglePick key={pause.id} pause={pause} onDone={onDone} />}
        {pause?.kind === "approval" && <Approval key={pause.id} pause={pause} onDone={onDone} />}
        <Delivered branch={branch} onDone={onDone} />
        <Checks branch={branch} />
        {branch.steps.length > 0 && <Metrics branch={branch} />}
      </Stack>
    </Card>
  );
}

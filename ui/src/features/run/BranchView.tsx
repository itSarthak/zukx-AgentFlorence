import { Alert, Badge, Card, Group, Stack, Text } from "@mantine/core";

import type { Branch } from "../../api/client";
import { AnglePick } from "./AnglePick";
import { Approval } from "./Approval";
import { Checks } from "./Checks";
import { Delivered } from "./Delivered";
import { Metrics } from "./Metrics";

export function BranchView({ branch, onDone }: { branch: Branch; onDone: () => unknown }) {
  const pause = branch.pauses.find((p) => p.status === "open");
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
        {pause?.kind === "angle" && <AnglePick key={pause.id} pause={pause} onDone={onDone} />}
        {pause?.kind === "approval" && <Approval key={pause.id} pause={pause} onDone={onDone} />}
        <Delivered branch={branch} onDone={onDone} />
        <Checks branch={branch} />
        {branch.steps.length > 0 && <Metrics branch={branch} />}
      </Stack>
    </Card>
  );
}

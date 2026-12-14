import { Alert, Button, Stack, Text } from "@mantine/core";

import { api } from "../../api/client";
import { useAction } from "../run/useAction";

/** Mounted while the dialog is open, so an earlier refusal is not carried into the next one. */
export function RerunDialog({ branchId, step, onCreated }: {
  branchId: string;
  step: string;
  onCreated: (branchId: string) => Promise<unknown>;
}) {
  const { act, busy, error } = useAction(() => {});
  return (
    <Stack>
      <Text size="sm">
        This makes a new branch that reuses the work before this step and calls the models again from here. The current
        branch is kept. In live mode the new calls cost money, up to the same limits.
      </Text>
      {error && <Alert color="red">{error}</Alert>}
      <Button loading={busy} onClick={() => void act(async () => onCreated((await api.rerun(branchId, step)).branch_id))}>
        Start re-run
      </Button>
    </Stack>
  );
}

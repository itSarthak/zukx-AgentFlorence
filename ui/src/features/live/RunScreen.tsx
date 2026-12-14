import { Alert, Badge, Button, Card, Group, Loader, Modal, SegmentedControl, Stack, Text, Title } from "@mantine/core";
import { useEffect, useRef, useState } from "react";

import { api, type Graph, type Run } from "../../api/client";
import { BranchView } from "../run/BranchView";
import { Feed, statusColour } from "./Feed";
import { PlaybackBar } from "./PlaybackBar";
import { RerunDialog } from "./RerunDialog";
import { label, StateGraph } from "./StateGraph";
import { moments, nodeStates, viewAt } from "./state";
import { useLive } from "./useLive";
import { usePlayback } from "./usePlayback";

export function RunScreen({ run, changes: statusChanges, branchId, onBranch, reload }: {
  run: Run;
  changes: number;
  branchId: string | null;
  onBranch: (id: string) => void;
  reload: () => Promise<unknown>;
}) {
  const branch = run.branches.find((b) => b.id === branchId) ?? run.branches[run.branches.length - 1];
  const items = useLive(branch?.id, `${branch?.status} ${statusChanges}`);
  const [graph, setGraph] = useState<Graph>();
  const [graphError, setGraphError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const changes = moments(items);
  const playback = usePlayback(changes.length);
  const shown = playback.cursor === null ? items : viewAt(items, playback.cursor);
  const feed = selected ? shown.filter((item) => item.node === selected) : shown;

  useEffect(() => {
    api
      .graph()
      .then((found) => (Array.isArray(found.nodes) ? setGraph(found) : setGraphError("The graph could not be read.")))
      .catch((problem: Error) => setGraphError(problem.message));
  }, []);

  // A different branch has its own history, so selection and replay do not carry over.
  const { live } = playback;
  useEffect(() => {
    live();
    setSelected(null);
    setConfirming(null);
  }, [branch?.id]);

  // The run's figures change as steps finish, which is more often than its status does.
  const finished = items.filter((i) => i.type === "step" && i.status !== "running").length;
  const counted = useRef(finished);
  useEffect(() => {
    if (finished > counted.current) void reload();
    counted.current = finished;
  }, [finished, reload]);

  // Keep the newest entry in view while following, unless the reader has scrolled up.
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useEffect(() => {
    const box = scroller.current;
    if (box && pinned.current) box.scrollTop = box.scrollHeight;
  }, [feed.length, playback.cursor]);

  if (!branch) return <Loader />;
  const busyBranch = branch.status === "queued" || branch.status === "running";
  const node = graph?.nodes.find((n) => n.id === selected);
  const reached = Boolean(selected && nodeStates(items)[selected]);
  const again = shown.flatMap((i) => (i.type === "step" && i.ordinal > 1 ? [i.node] : []));
  const name = (b: Run["branches"][number]) =>
    `${b.model} #${b.repetition}${b.forked_from ? ` from ${label(b.forked_from.step)}` : ""}`;

  const created = async (id: string) => {
    await reload();
    setConfirming(null);
    onBranch(id);
  };

  return (
    <Stack>
      {run.branches.length > 1 && (
        <SegmentedControl
          aria-label="Branch"
          value={branch.id}
          onChange={onBranch}
          data={run.branches.map((b) => ({ value: b.id, label: name(b) }))}
        />
      )}
      <div className={`run-grid${branch.status === "waiting" ? " needs-you" : ""}`}>
        <Card withBorder className="graph-card">
          <Stack gap="xs">
            <Group justify="space-between">
              <Title order={4}>Graph</Title>
              <Badge color={statusColour(branch.status)}>{branch.status}</Badge>
            </Group>
            {graphError && <Alert color="red">{graphError}</Alert>}
            {node ? (
              <Group gap="xs">
                <Text size="sm" fw={600} tt="capitalize">{label(node.id)}</Text>
                <Button
                  size="compact-sm"
                  variant="light"
                  disabled={!reached}
                  // One past the step's first moment, so it is already on screen when playing begins.
                  onClick={() => playback.play(changes.findIndex((m) => items.some((i) => i.id === m.id && i.node === node.id)) + 1)}
                >
                  Play from here
                </Button>
                <Button
                  size="compact-sm"
                  disabled={!reached || busyBranch || !node.rerunnable}
                  onClick={() => setConfirming(node.id)}
                >
                  Re-run from this step
                </Button>
              </Group>
            ) : (
              <Text size="xs" c="dimmed">Select a node to filter the activity, replay or re-run from it.</Text>
            )}
            {graph && (
              <StateGraph graph={graph} states={nodeStates(shown)} again={again} selected={selected} onSelect={setSelected} />
            )}
          </Stack>
        </Card>

        <Card withBorder className="activity">
          <Stack gap="sm">
            <Group justify="space-between">
              <Title order={4}>Activity{selected ? `: ${label(selected)}` : ""}</Title>
              {selected && (
                <Button size="compact-xs" variant="subtle" onClick={() => setSelected(null)}>Show all steps</Button>
              )}
            </Group>
            <PlaybackBar playback={playback} length={changes.length} />
            <div
              className="feed"
              ref={scroller}
              onScroll={(event) => {
                const box = event.currentTarget;
                pinned.current = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
              }}
            >
              <Feed key={branch.id} items={feed} />
            </div>
          </Stack>
        </Card>

        <div className="panel">
          <BranchView key={branch.id} branch={branch} onDone={reload} />
        </div>
      </div>

      <Modal opened={confirming !== null} onClose={() => setConfirming(null)} title={`Re-run from ${label(confirming ?? "")}`}>
        {confirming && <RerunDialog branchId={branch.id} step={confirming} onCreated={created} />}
      </Modal>
    </Stack>
  );
}

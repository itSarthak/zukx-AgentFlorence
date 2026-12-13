import { Accordion, Alert, Button, Card, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type Trace } from "../../api/client";
import { seconds } from "../run/Metrics";
import { CallView } from "./CallView";

export function TracePage({ runId }: { runId: string }) {
  const [trace, setTrace] = useState<Trace | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.trace(runId).then(setTrace).catch((problem: Error) => setError(problem.message));
  }, [runId]);

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{trace?.run.title ?? "Trace"}</Title>
        <Group>
          <Button component="a" href={`#run=${runId}`} variant="subtle">
            Open run
          </Button>
          <Button component="a" href={`/api/runs/${runId}/export.json`} variant="light">
            Export JSON
          </Button>
        </Group>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      {!trace && !error && <Loader />}
      {trace?.branches.map((branch) => (
        <Card withBorder key={branch.id}>
          <Text fw={600}>
            {branch.model}: {branch.status}
          </Text>
          <Text size="sm" c="dimmed">
            {Object.entries(branch.times)
              .map(([name, ms]) => `${name.replace("_ms", "").replace("_", " ")} ${seconds(ms)}`)
              .join(", ")}
          </Text>
          <Accordion multiple>
            {branch.attempts.map((attempt) => (
              <Accordion.Item key={attempt.id} value={attempt.id}>
                <Accordion.Control>
                  {attempt.step} #{attempt.ordinal} · {attempt.status} · {seconds(attempt.latency_ms ?? 0)}
                </Accordion.Control>
                {attempt.error && <Alert color="red">{attempt.error.message}</Alert>}
                <Accordion.Panel>
                  <Stack>
                    {attempt.gates.map((gate, i) => (
                      <Text size="sm" key={i}>
                        gate {gate.gate}: {gate.passed ? "passed" : "failed"}
                      </Text>
                    ))}
                    {attempt.findings.map((finding, i) => (
                      <Text size="sm" key={i}>
                        {finding.severity} finding: {finding.text}
                        {finding.resolved ? " (resolved)" : ""}
                      </Text>
                    ))}
                    {attempt.calls.map((call) => (
                      <CallView key={call.id} call={call} />
                    ))}
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
        </Card>
      ))}
    </Stack>
  );
}

import { Alert, Badge, Group, Image, Stack, Text } from "@mantine/core";

import { artifactUrl, type Branch } from "../../api/client";

export function Checks({ branch }: { branch: Branch }) {
  // Rows arrive oldest first, so the last one for a gate is the verdict that counts.
  const latest = new Map(branch.gates.map((g) => [g.gate, g.passed]));
  const failures = branch.gates.filter((g) => !g.passed);
  const open = branch.findings.filter((f) => !f.resolved);
  if (latest.size === 0 && open.length === 0) return null;
  return (
    <Stack gap="xs">
      <Text fw={600}>Checks</Text>
      <Group gap="xs">
        {[...latest].map(([gate, passed]) => (
          <Badge key={gate} color={passed ? "green" : "red"} variant="light">
            {`${gate}: ${passed ? "passed" : "failed"}`}
          </Badge>
        ))}
      </Group>
      {failures.map((failure, i) => (
        <Alert key={i} color="yellow" title={`The ${failure.gate} gate blocked an attempt`}>
          {failure.problems.map((problem) => (
            <Text size="sm" key={problem}>
              {problem}
            </Text>
          ))}
          {failure.frame && (
            <Image src={artifactUrl(failure.frame)} alt={`Frame that failed the ${failure.gate} gate`} w={180} />
          )}
        </Alert>
      ))}
      {open.length > 0 && (
        <Alert color="orange" title="Unresolved reviewer findings">
          {open.map((finding, i) => (
            <Text size="sm" key={i}>
              {finding.severity}: {finding.text}
            </Text>
          ))}
        </Alert>
      )}
    </Stack>
  );
}

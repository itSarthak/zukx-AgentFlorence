import { Table } from "@mantine/core";

import type { Branch, Metric } from "../../api/client";

/** An unknown figure is shown as unknown, never as zero. */
export function show(metric: Metric, prefix = ""): string {
  if (metric.value === null) return "unknown";
  return `${prefix}${metric.value}${metric.incomplete ? " (incomplete)" : ""}`;
}

export const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`;

export function Metrics({ branch }: { branch: Branch }) {
  const rows = [...branch.steps, { step: "Total", status: "", attempts: 0, ...branch.totals }];
  return (
    <Table.ScrollContainer minWidth={560}>
      <Table>
        <Table.Thead>
          <Table.Tr>
            {["Step", "Status", "Time", "Cost (US$)", "Input", "Output", "Total tokens"].map((h) => (
              <Table.Th key={h}>{h}</Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((row) => (
            <Table.Tr key={row.step}>
              <Table.Td>{row.step}</Table.Td>
              <Table.Td>{row.status}</Table.Td>
              <Table.Td>{seconds(row.latency_ms)}</Table.Td>
              <Table.Td>{show(row.cost_usd)}</Table.Td>
              <Table.Td>{show(row.input_tokens)}</Table.Td>
              <Table.Td>{show(row.output_tokens)}</Table.Td>
              <Table.Td>{show(row.total_tokens)}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

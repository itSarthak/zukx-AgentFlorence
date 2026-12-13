import { Table } from "@mantine/core";

import type { Branch, Metric } from "../../api/client";

const SMALLEST = 0.000001;

/** An unknown figure is shown as unknown, never as zero. Money arrives as exact decimal text and is
 * rounded here only for reading; exports keep every digit. */
export function show(metric: Metric, prefix = ""): string {
  const { value, incomplete } = metric;
  if (value === null) return "unknown";
  const note = incomplete ? " (incomplete)" : "";
  if (typeof value === "number") return `${prefix}${value}${note}`;
  const amount = Number(value);
  if (amount > 0 && amount < SMALLEST) return `under ${prefix}0.000001${note}`;
  return `${prefix}${Number(amount.toFixed(6))}${note}`;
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

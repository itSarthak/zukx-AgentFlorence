import { Alert, Anchor, Button, Group, Stack, Table, Title } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type HistoryRow } from "../../api/client";
import { seconds, show } from "../run/Metrics";

const HEADINGS = ["Date", "Article", "Models", "Voice", "Status", "Cost (US$)", "Input", "Output",
  "Total tokens", "Total time", "Active time", "Ratings"]; // prettier-ignore

export function HistoryPage() {
  const [rows, setRows] = useState<HistoryRow[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.runs().then(setRows).catch((problem: Error) => setError(problem.message));
  }, []);

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>History</Title>
        <Button component="a" href="/api/history.csv" variant="light">
          Export CSV
        </Button>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      <Table.ScrollContainer minWidth={900}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              {HEADINGS.map((h) => (
                <Table.Th key={h}>{h}</Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((row) => (
              <Table.Tr
                key={row.id}
                style={{ cursor: "pointer" }}
                onClick={() => (window.location.hash = `trace=${row.id}`)}
              >
                <Table.Td>{new Date(row.created_at).toLocaleString()}</Table.Td>
                <Table.Td>
                  <Anchor href={`#trace=${row.id}`}>{row.title}</Anchor>
                </Table.Td>
                <Table.Td>{row.models.join(", ")}</Table.Td>
                <Table.Td>{row.voice}</Table.Td>
                <Table.Td>{row.status}</Table.Td>
                <Table.Td>{show(row.totals.cost_usd, "$")}</Table.Td>
                <Table.Td>{show(row.totals.input_tokens)}</Table.Td>
                <Table.Td>{show(row.totals.output_tokens)}</Table.Td>
                <Table.Td>{show(row.totals.total_tokens)}</Table.Td>
                <Table.Td>{seconds(row.total_time_ms)}</Table.Td>
                <Table.Td>{seconds(row.active_time_ms)}</Table.Td>
                <Table.Td>
                  {row.videos
                    .filter((v) => v.rating !== null)
                    .map((v) => `${v.model}: ${v.rating}/5`)
                    .join(", ")}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  );
}

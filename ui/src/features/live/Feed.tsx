import { Alert, Badge, Button, Card, Code, Group, Image, Stack, Text } from "@mantine/core";
import { useState } from "react";

import { api, artifactUrl, type CallItem, type LiveItem, type Media } from "../../api/client";
import { seconds, show } from "../run/Metrics";
import { label } from "./StateGraph";

const COLOURS: Record<string, string> = {
  succeeded: "green", delivered: "green", reused: "teal", running: "blue", waiting: "yellow", failed: "red", unknown: "orange",
};
export const statusColour = (status: string) => COLOURS[status] ?? "gray";

type Output = {
  content?: unknown;
  is_error?: boolean;
  text?: string;
  tool_calls?: { id: string; name: string; input: Record<string, unknown> }[];
  status?: string;
  report?: { gates?: { gate: string; passed: boolean }[] };
  errors?: string[];
  characters?: number;
};

// Text is rendered as text: model output and article content are never treated as markup.
const block = (value: unknown) => (
  <Code block className="scroll">
    {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
  </Code>
);

/** Tool arguments, with source files shown as the code they are. */
function Arguments({ input }: { input: unknown }) {
  const { files, ...rest } = (input ?? {}) as { files?: unknown };
  const sources = Array.isArray(files)
    ? (files as { name?: string; source?: string }[]).map((f) => [f.name ?? "file", f.source ?? ""] as const)
    : Object.entries((files ?? {}) as Record<string, string>);
  return (
    <>
      {sources.map(([name, source]) => (
        <details key={name}>
          <summary>{name}</summary>
          {block(source)}
        </details>
      ))}
      {Object.keys(rest).length > 0 && block(rest)}
    </>
  );
}

function Player({ media }: { media: Media }) {
  const src = artifactUrl(media.artifact);
  const name = `${media.role} ${media.artifact.slice(0, 8)}`;
  if (media.role === "audio") return <audio controls preload="none" src={src} aria-label={name} />;
  if (media.role === "video") return <video controls preload="none" src={src} aria-label={name} width={180} />;
  return <Image src={src} alt={name} w={100} />;
}

function Generated({ call }: { call: CallItem }) {
  const output = (call.output ?? {}) as Output;
  if (call.kind === "tool") {
    const { tool, input } = (call.input ?? {}) as { tool?: string; input?: unknown };
    return (
      <>
        <details>
          <summary>Arguments of {tool ?? call.model}</summary>
          <Arguments input={input} />
        </details>
        {output.content != null && (
          <Text size="sm" c={output.is_error ? "red" : "dimmed"} className="wrap">{String(output.content)}</Text>
        )}
      </>
    );
  }
  return (
    <>
      {typeof output.content === "string" && output.content !== "" && block(output.content)}
      {output.tool_calls?.map((tool) => (
        <div key={tool.id}>
          <Group gap={6}>
            <Text size="sm">called</Text>
            <Code>{tool.name}</Code>
          </Group>
          <details>
            <summary>Arguments</summary>
            <Arguments input={tool.input} />
          </details>
        </div>
      ))}
      {typeof output.text === "string" && block(output.text)}
      {output.characters !== undefined && <Text size="sm">{output.characters} characters spoken</Text>}
      {output.report?.gates && (
        <Group gap={6}>
          {output.report.gates.map((gate) => (
            <Badge key={gate.gate} variant="light" color={gate.passed ? "green" : "red"}>{gate.gate}</Badge>
          ))}
        </Group>
      )}
      {output.errors?.map((error) => <Text key={error} size="sm" c="red">{error}</Text>)}
      {call.media.length > 0 && (
        <Group gap="xs">{call.media.map((m) => <Player key={`${m.role}-${m.artifact}`} media={m} />)}</Group>
      )}
    </>
  );
}

function Call({ call }: { call: CallItem }) {
  const [input, setInput] = useState<unknown>();
  const [error, setError] = useState("");
  const load = () =>
    api.call(call.call_id).then((full) => setInput(full.input)).catch((problem: Error) => setError(problem.message));

  return (
    <Card withBorder padding="sm" className="item">
      <Stack gap={6}>
        <Group gap="xs">
          <Badge variant="filled" color={call.kind === "tool" ? "grape" : "indigo"}>{call.kind}</Badge>
          <Text size="sm" fw={500}>{call.model}</Text>
          <Badge variant="outline" color={statusColour(call.status)}>{call.status}</Badge>
          {call.latency_ms !== null && (
            <Text size="xs" c="dimmed">{seconds(call.latency_ms)}, cost {show(call.cost_usd, "$")}</Text>
          )}
        </Group>
        {call.error != null && block(call.error)}
        <Generated call={call} />
        {call.kind !== "tool" &&
          (input === undefined ? (
            <Button variant="subtle" size="compact-xs" w="fit-content" onClick={() => void load()}>
              Show full input
            </Button>
          ) : (
            block(input)
          ))}
        {error && <Alert color="red">{error}</Alert>}
      </Stack>
    </Card>
  );
}

function Entry({ item }: { item: LiveItem }) {
  if (item.type === "call") return <Call call={item} />;
  if (item.type === "step") {
    return (
      <div className="item">
        <Group gap="xs" mt="xs">
          <Text fw={700} tt="capitalize">{label(item.node)}</Text>
          <Badge color={statusColour(item.status)}>{item.status}</Badge>
          {item.ordinal > 1 && <Text size="xs" c="dimmed">again (#{item.ordinal})</Text>}
        </Group>
        {item.error && <Text size="sm" c="red">{item.error}</Text>}
      </div>
    );
  }
  if (item.type === "gate") {
    return (
      <div className="item">
        <Badge variant="dot" color={item.passed ? "green" : "red"}>
          {`check ${item.gate} ${item.passed ? "ok" : "blocked"}`}
        </Badge>
        {!item.passed && item.problems.map((p) => <Text key={p} size="sm" c="dimmed">{p}</Text>)}
      </div>
    );
  }
  return (
    <div className="item">
      <Text size="sm">You decided ({item.client})</Text>
      <details>
        <summary>What was sent</summary>
        {block(item.edits)}
      </details>
    </div>
  );
}

export function Feed({ items }: { items: LiveItem[] }) {
  return (
    <Stack gap="xs" role="log" aria-label="Activity">
      {items.length === 0 && <Text c="dimmed">Nothing has happened yet.</Text>}
      {items.map((item) => <Entry key={item.id} item={item} />)}
    </Stack>
  );
}

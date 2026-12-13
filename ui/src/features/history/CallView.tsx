import { Badge, Code, Group, Image, Stack, Text } from "@mantine/core";

import { artifactUrl, type Media, type TraceCall } from "../../api/client";
import { show } from "../run/Metrics";

function Player({ media, kind }: { media: Media; kind: string }) {
  const src = artifactUrl(media.artifact);
  const label = `${media.role} of ${kind}`;
  if (media.role === "audio") return <audio controls preload="none" src={src} aria-label={label} />;
  if (media.role === "video") return <video controls preload="none" src={src} aria-label={label} width={180} />;
  return <Image src={src} alt={label} w={120} />;
}

// Text is rendered as text: model output and article content are never treated as markup.
const block = (value: unknown) => (
  <Code block style={{ maxHeight: 240, overflow: "auto", whiteSpace: "pre-wrap" }}>
    {JSON.stringify(value, null, 2)}
  </Code>
);

export function CallView({ call }: { call: TraceCall }) {
  return (
    <Stack gap={4}>
      <Group gap="xs">
        <Badge variant="light">{call.kind}</Badge>
        <Text size="sm">{call.requested_model}</Text>
        <Badge color={call.status === "succeeded" ? "green" : "red"} variant="outline">
          {call.status}
        </Badge>
        <Text size="sm" c="dimmed">
          {call.latency_ms ?? "unknown"} ms, cost {show(call.cost_usd, "$")}
        </Text>
      </Group>
      {call.error != null && block(call.error)}
      <Group gap="xs">
        {call.media.map((media) => (
          <Player key={`${media.role}-${media.artifact}`} media={media} kind={call.kind} />
        ))}
      </Group>
      <details>
        <summary>Input</summary>
        {block(call.input)}
      </details>
      <details>
        <summary>Output</summary>
        {block(call.output)}
      </details>
    </Stack>
  );
}

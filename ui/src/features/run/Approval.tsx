import { Alert, Button, Card, NativeSelect, Stack, Text, Textarea, Title } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type Pause, type Theme } from "../../api/client";
import { useAction } from "./useAction";

const VOICES = ["fake"];

export function Approval({ pause, onDone }: { pause: Pause; onDone: () => unknown }) {
  const [lines, setLines] = useState(pause.payload.plan?.lines ?? []);
  const [themes, setThemes] = useState<Theme[]>([]);
  const [theme, setTheme] = useState(pause.payload.theme ?? "");
  const [voice, setVoice] = useState(pause.payload.voice?.provider ?? "fake");
  const { act, busy, error } = useAction(onDone);
  const words = lines.map((l) => l.text).join(" ").split(/\s+/).filter(Boolean).length;

  useEffect(() => {
    api.themes().then(setThemes).catch(() => setThemes([]));
  }, []);

  const approve = () =>
    act(() =>
      api.decide(pause, "approve", {
        plan: { lines },
        theme,
        voice: { ...pause.payload.voice, provider: voice },
      }),
    );

  return (
    <Stack>
      <Title order={4}>Review and approve</Title>
      {pause.reason && <Alert color="red">{pause.reason}</Alert>}
      {pause.payload.warnings?.map((warning) => (
        <Alert key={warning} color="yellow">
          {warning}
        </Alert>
      ))}
      {lines.map((line, i) => (
        <Card key={i} withBorder padding="sm">
          <Textarea
            label={`Line ${i + 1}`}
            autosize
            value={line.text}
            onChange={(event) => {
              const text = event.currentTarget.value;
              setLines(lines.map((l, j) => (j === i ? { ...l, text } : l)));
            }}
          />
          <Text size="xs" c="dimmed">
            {line.diagram_change}. Appears: {line.appears}. Leaves: {line.leaves}. Carries over:{" "}
            {line.carries_over}. Readout: {line.readout}
          </Text>
        </Card>
      ))}
      <Text size="sm">{words} words</Text>
      <NativeSelect
        label="Theme"
        data={themes.length ? themes.map((t) => t.name) : [theme]}
        value={theme}
        onChange={(e) => setTheme(e.currentTarget.value)}
      />
      <NativeSelect label="Voice" data={VOICES} value={voice} onChange={(e) => setVoice(e.currentTarget.value)} />
      {error && <Alert color="red">{error}</Alert>}
      <Button loading={busy} onClick={() => void approve()}>
        Approve
      </Button>
    </Stack>
  );
}

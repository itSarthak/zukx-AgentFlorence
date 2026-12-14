import { ActionIcon, Button, Group, SegmentedControl, Slider, Text } from "@mantine/core";
import { Pause, Play, SkipBack, SkipForward } from "lucide-react";

import type { Playback } from "./usePlayback";

export function PlaybackBar({ playback, length }: { playback: Playback; length: number }) {
  const { cursor } = playback;
  if (cursor === null) {
    return (
      <Button variant="light" size="xs" w="fit-content" leftSection={<Play size={16} />} disabled={!length} onClick={() => playback.play(0)}>
        Replay from the start
      </Button>
    );
  }
  return (
    <Group gap="sm" wrap="wrap">
      <ActionIcon variant="default" aria-label="Step back" onClick={() => playback.seek(cursor - 1)}>
        <SkipBack size={16} />
      </ActionIcon>
      <ActionIcon aria-label={playback.playing ? "Pause replay" : "Play replay"} onClick={playback.toggle}>
        {playback.playing ? <Pause size={16} /> : <Play size={16} />}
      </ActionIcon>
      <ActionIcon variant="default" aria-label="Step forward" onClick={() => playback.seek(cursor + 1)}>
        <SkipForward size={16} />
      </ActionIcon>
      <Slider
        style={{ flex: 1, minWidth: 140 }}
        min={0}
        max={length}
        value={cursor}
        onChange={playback.seek}
        label={null}
        thumbProps={{ "aria-label": "Replay position" }}
      />
      <Text size="sm" c="dimmed">{cursor} / {length}</Text>
      <SegmentedControl
        size="xs"
        aria-label="Replay speed"
        value={String(playback.speed)}
        onChange={(value) => playback.setSpeed(Number(value))}
        data={[{ value: "1", label: "1x" }, { value: "2", label: "2x" }, { value: "4", label: "4x" }]}
      />
      <Button size="xs" variant="outline" onClick={playback.live}>Back to live</Button>
    </Group>
  );
}

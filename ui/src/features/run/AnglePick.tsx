import { Alert, Button, Radio, Stack, TextInput, Title } from "@mantine/core";
import { useState } from "react";

import { api, type Pause } from "../../api/client";
import { useAction } from "./useAction";

export function AnglePick({ pause, onDone }: { pause: Pause; onDone: () => unknown }) {
  const [index, setIndex] = useState("0");
  const [text, setText] = useState("");
  const { act, busy, error } = useAction(onDone);
  const edits = text.trim() ? { text: text.trim() } : { index: Number(index) };

  return (
    <Stack>
      <Title order={4}>Pick an angle</Title>
      <Radio.Group value={index} onChange={setIndex}>
        <Stack gap="xs">
          {pause.payload.angles?.map((angle, i) => (
            <Radio key={i} value={String(i)} label={angle.title} description={angle.idea} />
          ))}
        </Stack>
      </Radio.Group>
      <TextInput label="Or write your own" value={text} onChange={(e) => setText(e.currentTarget.value)} />
      {error && <Alert color="red">{error}</Alert>}
      <Button loading={busy} onClick={() => void act(() => api.decide(pause, "choose", edits))}>
        Use this angle
      </Button>
    </Stack>
  );
}

import { Alert, Button, Group, Radio, Stack, TextInput } from "@mantine/core";
import { useState } from "react";

import { api, artifactUrl, type Branch } from "../../api/client";
import { useAction } from "./useAction";

export function Delivered({ branch, onDone }: { branch: Branch; onDone: () => unknown }) {
  const [rating, setRating] = useState(branch.rating ? String(branch.rating) : "");
  const [note, setNote] = useState(branch.rating_note ?? "");
  const { act, busy, error } = useAction(onDone);
  if (!branch.video) return null;

  return (
    <Stack>
      <video
        aria-label="Delivered video"
        src={artifactUrl(branch.video.hash)}
        controls
        style={{ width: 270, height: 480, background: "#000" }}
      />
      <Radio.Group value={rating} onChange={setRating} label="Rate this video">
        <Group>
          {[1, 2, 3, 4, 5].map((n) => (
            <Radio key={n} value={String(n)} label={n} aria-label={`Rating ${n}`} />
          ))}
        </Group>
      </Radio.Group>
      <TextInput label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} />
      {error && <Alert color="red">{error}</Alert>}
      <Button
        loading={busy}
        disabled={!rating}
        onClick={() => void act(() => api.rate(branch.id, Number(rating), note))}
      >
        Save rating
      </Button>
    </Stack>
  );
}

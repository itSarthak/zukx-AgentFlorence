import { Alert, Button, NativeSelect, Stack, Textarea, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type Model } from "../../api/client";
import { useAction } from "./useAction";

export function StartForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [article, setArticle] = useState("");
  const [title, setTitle] = useState("");
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState("");
  const { act, busy, error } = useAction(() => {});

  useEffect(() => {
    api
      .models()
      .then((found) => {
        setModels(found);
        setModel((chosen) => chosen || (found[0]?.id ?? ""));
      })
      .catch(() => setModels([]));
  }, []);

  const start = () =>
    act(async () => {
      const config = { title, models: [model], mode: "single" };
      onStarted((await api.start(article, config)).id);
    });

  return (
    <Stack>
      <Textarea
        label="Article"
        description="Markdown or plain text, up to 50,000 characters"
        autosize
        minRows={8}
        maxRows={20}
        value={article}
        onChange={(event) => setArticle(event.currentTarget.value)}
      />
      <TextInput label="Title (optional)" value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
      <NativeSelect
        label="Model"
        data={models.map((m) => m.id)}
        value={model}
        onChange={(event) => setModel(event.currentTarget.value)}
      />
      {error && <Alert color="red">{error}</Alert>}
      <Button onClick={() => void start()} loading={busy} disabled={!article.trim() || !model}>
        Start
      </Button>
    </Stack>
  );
}

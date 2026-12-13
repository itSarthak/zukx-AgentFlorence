import { Alert, Button, Stack, Textarea, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type ConfigSchema, type Model, type Theme } from "../../api/client";
import { ConfigPanel, initialDraft, runConfig } from "../config/ConfigPanel";
import { useAction } from "./useAction";

export function StartForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [article, setArticle] = useState("");
  const [title, setTitle] = useState("");
  const [models, setModels] = useState<Model[]>([]);
  const [themes, setThemes] = useState<Theme[]>([]);
  const [draft, setDraft] = useState(initialDraft);
  const [schema, setSchema] = useState<ConfigSchema>();
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState<{ config: string; messages: string[] }>();
  const { act, busy, error } = useAction(() => {});

  useEffect(() => {
    Promise.all([api.configSchema(), api.models(), api.themes()]).then(([config, found, availableThemes]) => {
      setSchema(config);
      setModels(found);
      setThemes(availableThemes);
      const preferred = found.find((model) => model.ready && model.provider !== "fake");
      const first = preferred ?? found.find((model) => model.ready);
      if (first) setDraft((current) => ({ ...current, models: [first.id] }));
    }).catch((problem: Error) => setLoadError(problem.message));
  }, []);

  const config = runConfig(title, draft, schema);
  const configKey = JSON.stringify(config);
  const hasNotice = notice?.config === configKey;
  const start = () =>
    act(async () => {
      const check = await api.preflight(config);
      if (!check.ready) throw new Error(check.errors.join("\n"));
      if (check.degradations.length && !hasNotice) {
        setNotice({ config: configKey, messages: check.degradations });
        return;
      }
      onStarted((await api.start(article, config)).id);
    });

  return (
    <Stack>
      <Textarea label="Article" description="Markdown or plain text, up to 50,000 characters"
        autosize minRows={8} maxRows={20} value={article}
        onChange={(event) => setArticle(event.currentTarget.value)}
      />
      <TextInput label="Title (optional)" value={title} onChange={(event) => setTitle(event.currentTarget.value)} />
      <ConfigPanel draft={draft} update={(changes) => setDraft((current) => ({ ...current, ...changes }))}
        schema={schema} models={models} themes={themes}
      />
      {(loadError || error) && <Alert color="red" style={{ whiteSpace: "pre-line" }}>{loadError || error}</Alert>}
      {hasNotice && <Alert color="yellow" style={{ whiteSpace: "pre-line" }}>{notice.messages.join("\n")}</Alert>}
      <Button onClick={() => void start()} loading={busy} disabled={!article.trim() || !draft.models.length}>
        {hasNotice ? "Start with these settings" : "Start"}
      </Button>
    </Stack>
  );
}

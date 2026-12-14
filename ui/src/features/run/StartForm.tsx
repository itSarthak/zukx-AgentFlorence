import { Alert, Anchor, Badge, Button, Group, Textarea, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type ConfigSchema, type Graph, type Model, type RunRow, type Theme } from "../../api/client";
import { ConfigPanel, initialDraft, runConfig } from "../config/ConfigPanel";
import { Tile } from "../config/Tile";
import { statusColour } from "../live/Feed";
import { label } from "../live/StateGraph";
import { useAction } from "./useAction";

export function StartForm({ onStarted, recent = [] }: {
  onStarted: (id: string) => void;
  recent?: RunRow[];
}) {
  const [article, setArticle] = useState("");
  const [title, setTitle] = useState("");
  const [models, setModels] = useState<Model[]>([]);
  const [themes, setThemes] = useState<Theme[]>([]);
  const [draft, setDraft] = useState(initialDraft);
  const [schema, setSchema] = useState<ConfigSchema>();
  const [graph, setGraph] = useState<Graph>();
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
    // The preview is an extra: the form works without it.
    api.graph().then((found) => Array.isArray(found.nodes) && setGraph(found)).catch(() => {});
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
    <div className="bento">
      <Tile title="Article" span={8}>
        <Textarea label="Article" description="Markdown or plain text, up to 50,000 characters"
          autosize minRows={11} maxRows={18} value={article}
          onChange={(event) => setArticle(event.currentTarget.value)}
        />
        <TextInput label="Title (optional)" value={title} onChange={(event) => setTitle(event.currentTarget.value)} />
      </Tile>
      <Tile title="What will run">
        {graph && (
          <Group gap={6} aria-label="Workflow steps">
            {graph.nodes.filter((node) => node.kind !== "placeholder").map((node, i) => (
              <Badge key={node.id} variant={node.kind === "pause" ? "outline" : "light"}
                color={node.kind === "pause" ? "yellow" : "green"}>
                {`${i + 1}. ${label(node.id)}`}
              </Badge>
            ))}
          </Group>
        )}
        {(loadError || error) && <Alert color="red" style={{ whiteSpace: "pre-line" }}>{loadError || error}</Alert>}
        {hasNotice && <Alert color="yellow" style={{ whiteSpace: "pre-line" }}>{notice.messages.join("\n")}</Alert>}
        <Button size="md" onClick={() => void start()} loading={busy} disabled={!article.trim() || !draft.models.length}>
          {hasNotice ? "Start with these settings" : "Start from the first step"}
        </Button>
      </Tile>
      <ConfigPanel draft={draft} update={(changes) => setDraft((current) => ({ ...current, ...changes }))}
        schema={schema} models={models} themes={themes}
      />
      {recent.length > 0 && (
        <Tile title="Recent runs">
          {recent.slice(0, 8).map((row) => (
            <Group key={row.id} justify="space-between" wrap="nowrap" gap="xs">
              <Anchor href={`#run=${row.id}`} size="sm" truncate>{row.title}</Anchor>
              <Badge variant="light" color={statusColour(row.status)}>{row.status}</Badge>
            </Group>
          ))}
        </Tile>
      )}
    </div>
  );
}

import { Alert, Button, NativeSelect, NumberInput, SimpleGrid, Stack, Textarea, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";

import { api, type Model, type WorkingLimits } from "../../api/client";
import { useAction } from "./useAction";

const limitFields = [
  { name: "max_cost_usd", label: "Maximum cost (USD)", min: 0, decimal: true },
  { name: "max_turns", label: "Maximum model turns", min: 1, decimal: false },
  { name: "max_minutes", label: "Maximum working minutes", min: 1, decimal: false },
] as const;

export function StartForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [article, setArticle] = useState("");
  const [title, setTitle] = useState("");
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState("");
  const [limits, setLimits] = useState<Partial<Record<keyof WorkingLimits, string | number>>>({});
  const [defaults, setDefaults] = useState<WorkingLimits>();
  const { act, busy, error } = useAction(() => {});

  useEffect(() => {
    api.configSchema().then((config) => setDefaults(config.defaults.limits)).catch(() => {});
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
      const enteredLimits = Object.fromEntries(Object.entries(limits).filter(([, value]) => value !== ""));
      const config = { title, models: [model], mode: "single", limits: enteredLimits };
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
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        {limitFields.map(({ name, label, min, decimal }) => (
          <NumberInput
            key={name}
            label={label}
            placeholder={defaults ? String(defaults[name]) : undefined}
            value={limits[name] ?? ""}
            onChange={(value) => setLimits((previous) => ({ ...previous, [name]: value }))}
            min={min}
            allowDecimal={decimal}
            allowNegative={false}
          />
        ))}
      </SimpleGrid>
      {error && <Alert color="red">{error}</Alert>}
      <Button onClick={() => void start()} loading={busy} disabled={!article.trim() || !model}>
        Start
      </Button>
    </Stack>
  );
}

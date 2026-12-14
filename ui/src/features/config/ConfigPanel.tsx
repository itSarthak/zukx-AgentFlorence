import { Checkbox, MultiSelect, NativeSelect, NumberInput, SimpleGrid, Textarea, TextInput } from "@mantine/core";
import { useState } from "react";

import type { ConfigSchema, Model, Theme, Voice, WorkingLimits } from "../../api/client";
import { Tile } from "./Tile";
import { VoiceFields } from "./VoiceFields";

type FieldValues = Record<string, string | number>;
type ModelParams = Record<string, FieldValues>;
type Prompts = Record<string, { system?: string; user?: string }>;

export type Draft = {
  mode: string;
  models: string[];
  repetitions: number;
  shared_model: string;
  theme: string;
  research: boolean;
  prompts: Prompts;
  step_params: ModelParams;
  script_instructions: string;
  audio_instructions: string;
  voice: Voice;
  limits: FieldValues;
  shared_limits: FieldValues;
};

export const initialDraft: Draft = {
  mode: "single", models: [], repetitions: 1, shared_model: "", theme: "manim-style-ui", research: false,
  prompts: {}, step_params: {}, script_instructions: "", audio_instructions: "",
  voice: { provider: "fake", voice_id: "default" }, limits: {}, shared_limits: {},
};

const limitLabels = {
  max_cost_usd: "Maximum cost (USD)",
  max_turns: "Maximum model turns",
  max_minutes: "Maximum working minutes",
  review_rounds: "Review fix rounds",
  gate_retries: "Gate retries",
} satisfies Record<keyof WorkingLimits, string>;

type LimitField = keyof WorkingLimits;
const limitKeys = Object.keys(limitLabels) as LimitField[];

const paramLabels: Record<string, string> = {
  temperature: "Temperature", max_output_tokens: "Maximum output tokens", effort: "Effort",
};

const nonempty = (fields: FieldValues) =>
  Object.fromEntries(Object.entries(fields).filter(([, value]) => value !== ""));

const modelIdsFor = (draft: Draft, step: string, schema: ConfigSchema | undefined) => {
  if (step === "reviewer") return [schema?.reviewer ?? ""];
  if (draft.mode === "scene_writer" && step !== "scene_writer") return [draft.shared_model];
  return draft.models;
};

export function runConfig(title: string, draft: Draft, schema: ConfigSchema | undefined) {
  const params = Object.entries(draft.step_params).map(([step, values]) => [
    step,
    Object.fromEntries(Object.entries(nonempty(values)).filter(([name, value]) =>
      modelIdsFor(draft, step, schema).every((id) => {
        const model = schema?.models?.[id];
        return model?.controls[name]?.supported &&
          (name !== "effort" || model.effort_levels.includes(String(value)));
      }),
    )),
  ]);
  return {
    title, mode: draft.mode, models: draft.models, theme: draft.theme, research: draft.research,
    ...(draft.mode !== "single" ? { repetitions: draft.repetitions } : {}),
    ...(draft.mode === "scene_writer" ? { shared_model: draft.shared_model } : {}),
    limits: nonempty(draft.limits), shared_limits: nonempty(draft.shared_limits),
    voice: draft.voice, prompts: draft.prompts, step_params: Object.fromEntries(params),
    script_instructions: draft.script_instructions, audio_instructions: draft.audio_instructions,
  };
}

function LimitFields({ schema, shared, limits, onChange }: {
  schema: ConfigSchema | undefined; shared?: boolean; limits: FieldValues;
  onChange: (next: FieldValues) => void;
}) {
  return (
    <SimpleGrid cols={{ base: 1, xs: 2 }}>
      {limitKeys.map((name) => {
        const field = schema?.schema?.$defs.Limits?.properties?.[name];
        const defaults = shared ? schema?.defaults.shared_limits : schema?.defaults.limits;
        const integer = name !== "max_cost_usd";
        const min = field?.minimum ?? (integer && field?.exclusiveMinimum === 0 ? 1 : 0);
        return (
          <NumberInput key={name} label={shared ? `Shared ${limitLabels[name].toLowerCase()}` : limitLabels[name]}
            min={min} max={field?.maximum} allowDecimal={!integer}
            placeholder={defaults?.[name] === undefined ? undefined : String(defaults[name])}
            value={limits[name] ?? ""} onChange={(value) => onChange({ ...limits, [name]: value })}
          />
        );
      })}
    </SimpleGrid>
  );
}

export function ConfigPanel({ draft, update, schema, models, themes }: {
  draft: Draft; update: (changes: Partial<Draft>) => void;
  schema: ConfigSchema | undefined; models: Model[]; themes: Theme[];
}) {
  const [step, setStep] = useState("scene_writer");
  const modelChoices = models.map((model) => ({
    value: model.id, disabled: !model.ready,
    label: model.reason ? `${model.id} (${model.reason})` : model.id,
  }));
  const modes = schema?.schema?.$defs.ComparisonMode?.enum ?? ["single"];
  const steps = schema?.schema?.$defs.StepName?.enum ?? ["scene_writer"];
  const chosen = modelIdsFor(draft, step, schema).map((id) => schema?.models?.[id]);
  const disabled = (name: string) => chosen.find((model) => !model?.controls[name]?.supported);
  const supports = (name: string) => chosen.length > 0 && chosen.every((model) => model?.controls[name]?.supported);
  const effort = (chosen[0]?.effort_levels ?? []).filter((level) =>
    chosen.every((model) => model?.effort_levels.includes(level)),
  );
  const setParam = (name: string, value: string | number) => update({
    step_params: { ...draft.step_params, [step]: { ...draft.step_params[step], [name]: value } },
  });
  const comparisons = schema?.availability?.comparison;
  const research = schema?.availability?.research;
  const modeLabels: Record<string, string> = { single: "Single run", scene_writer: "Scene writer comparison", end_to_end: "End-to-end comparison" };
  const repetition = schema?.schema?.properties?.repetitions;

  return (
    <>
      <Tile title="Models">
        <NativeSelect label="Mode" value={draft.mode} description={comparisons}
          data={modes.map((value) => ({ value, label: modeLabels[value] ?? value, disabled: value !== "single" && !!comparisons }))}
          onChange={(event) => update({ mode: event.currentTarget.value, models: draft.models.slice(0, 1) })}
        />
        {draft.mode === "single" ? (
          <NativeSelect label="Model" value={draft.models[0] ?? ""} data={[{ value: "", label: "Select a ready model", disabled: true }, ...modelChoices]}
            onChange={(event) => update({ models: [event.currentTarget.value] })}
          />
        ) : <MultiSelect label="Models" value={draft.models} data={modelChoices} onChange={(value) => update({ models: value })} />}
        <NumberInput label="Repetitions" value={draft.repetitions} min={repetition?.minimum ?? 1}
          max={repetition?.maximum ?? 10} allowDecimal={false} disabled={draft.mode === "single"}
          onChange={(value) => update({ repetitions: value === "" ? 1 : Number(value) })}
        />
        <NativeSelect label="Shared-step model" value={draft.shared_model}
          disabled={draft.mode !== "scene_writer"} description="Used in scene-writer comparisons."
          data={[{ value: "", label: "Select a shared model", disabled: true }, ...modelChoices]}
          onChange={(event) => update({ shared_model: event.currentTarget.value })}
        />
      </Tile>
      <Tile title="Look and voice">
        <NativeSelect label="Theme" value={draft.theme}
          data={themes.length ? themes.map((theme) => ({ value: theme.name, label: theme.name, disabled: !theme.ready })) : [draft.theme]}
          onChange={(event) => update({ theme: event.currentTarget.value })}
        />
        <VoiceFields catalog={schema?.voices} value={draft.voice} onChange={(voice) => update({ voice })} />
      </Tile>
      <Tile title="Limits">
        <LimitFields schema={schema} limits={draft.limits} onChange={(limits) => update({ limits })} />
        {draft.mode === "scene_writer" && <LimitFields shared schema={schema} limits={draft.shared_limits}
          onChange={(shared_limits) => update({ shared_limits })} />}
      </Tile>
      <Tile title="Direction">
        <Checkbox label="Research" checked={draft.research} disabled={!!research}
          description={research} onChange={(event) => update({ research: event.currentTarget.checked })}
        />
        <TextInput label="Script instructions" value={draft.script_instructions}
          onChange={(event) => update({ script_instructions: event.currentTarget.value })}
        />
        <TextInput label="Audio instructions" value={draft.audio_instructions}
          onChange={(event) => update({ audio_instructions: event.currentTarget.value })}
        />
      </Tile>
      <Tile title="Per-step tuning" span={8}>
        <NativeSelect label="Step settings" value={step}
          data={steps.map((value) => ({ value, label: value.replaceAll("_", " ") }))}
          onChange={(event) => setStep(event.currentTarget.value)}
        />
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
        {Object.entries(paramLabels).map(([name, label]) => {
          const enabled = supports(name);
          const value = enabled ? draft.step_params[step]?.[name] ?? "" : "";
          const reason = enabled ? undefined : disabled(name)?.controls[name]?.reason ?? "Unavailable for the selected models.";
          return name === "effort" ? (
            <NativeSelect key={name} label={label} disabled={!enabled} description={reason}
              value={effort.includes(String(value)) ? value : ""}
              data={[{ value: "", label: "Model default" }, ...effort]}
              onChange={(event) => setParam(name, event.currentTarget.value)}
            />
          ) : (
            <NumberInput key={name} label={label} disabled={!enabled} description={reason}
              min={name === "temperature" ? 0 : 1} allowDecimal={name === "temperature"}
              max={name === "temperature" ? 2 : enabled ? Math.min(...chosen.map((model) => model?.max_output_tokens ?? Infinity)) : undefined}
              value={value} onChange={(next) => setParam(name, next === "" ? "" : Number(next))}
            />
          );
        })}
        </SimpleGrid>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          {(["system", "user"] as const).map((kind) => (
            <Textarea key={kind} label={kind === "system" ? "System prompt" : "User prompt"}
              placeholder="Versioned default" autosize minRows={2} maxRows={8} value={draft.prompts[step]?.[kind] ?? ""}
              onChange={(event) => update({ prompts: { ...draft.prompts, [step]: {
                ...draft.prompts[step], [kind]: event.currentTarget.value,
              } } })}
            />
          ))}
        </SimpleGrid>
      </Tile>
    </>
  );
}

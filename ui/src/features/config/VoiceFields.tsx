import { NativeSelect, NumberInput, SimpleGrid, Stack, TextInput } from "@mantine/core";

import type { Voice, VoiceControls } from "../../api/client";

const labels: Record<string, string> = {
  fake: "Stand-in voice",
  sarvam: "Sarvam",
  elevenlabs: "ElevenLabs",
  pace: "Pace",
  stability: "Stability",
  similarity_boost: "Similarity boost",
  style: "Style",
  speed: "Speed",
};

export function VoiceFields({ catalog, value, onChange }: {
  catalog: Record<string, VoiceControls> | undefined;
  value: Voice;
  onChange: (voice: Voice) => void;
}) {
  if (!catalog) return null;
  const selected = catalog[value.provider];
  if (!selected) return null;
  const model = value.model ?? selected.default_model;
  const settings = selected.models[model]?.settings ?? [];

  return (
    <Stack gap="sm">
      <NativeSelect label="Voice provider" value={value.provider} data={Object.entries(catalog).map(([id, voice]) => {
        const reason = voice.models[voice.default_model]?.reasons.join("; ");
        return { value: id, label: reason ? `${labels[id] ?? id} (${reason})` : labels[id] ?? id, disabled: !!reason };
      })} onChange={(event) => {
        const provider = event.currentTarget.value;
        onChange({ provider, voice_id: catalog[provider]?.requires_voice_id ? "" : "default" });
      }} />
      {value.provider !== "fake" && (
        <>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NativeSelect label="Voice model" value={model} data={Object.entries(selected.models).map(([id, option]) => ({
              value: id, label: option.reasons.length ? `${id} (${option.reasons.join("; ")})` : id,
              disabled: option.reasons.length > 0,
            }))} onChange={(event) => onChange({
              provider: value.provider, voice_id: value.voice_id, model: event.currentTarget.value,
            })} />
            <TextInput label="Voice ID" value={value.voice_id} required={selected.requires_voice_id}
              description={selected.requires_voice_id ? "Use a voice ID from your ElevenLabs account." : "Use default or a Sarvam speaker ID."}
              onChange={(event) => onChange({ ...value, voice_id: event.currentTarget.value })}
            />
          </SimpleGrid>
          <SimpleGrid cols={{ base: 1, sm: 3 }}>
            {Object.entries(selected.controls).map(([name, control]) => {
              const topLevel = name === "pace" || name === "stability";
              const raw = topLevel ? value[name] : value.other?.[name];
              const supported = settings.includes(name);
              return (
                <NumberInput key={name} label={labels[name] ?? name} disabled={!supported}
                  description={supported ? undefined : control.reason}
                  min={control.min} max={control.max} step={0.05}
                  value={supported && typeof raw === "number" ? raw : ""}
                  onChange={(next) => {
                    const number = next === "" ? undefined : Number(next);
                    if (topLevel) {
                      onChange({ ...value, [name]: number });
                    } else {
                      const other = { ...value.other };
                      if (number === undefined) delete other[name];
                      else other[name] = number;
                      onChange({ ...value, other });
                    }
                  }}
                />
              );
            })}
          </SimpleGrid>
        </>
      )}
    </Stack>
  );
}

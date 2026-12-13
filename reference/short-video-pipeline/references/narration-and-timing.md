# Narration and timing with Sarvam

Research by a Sonnet subagent reading docs.sarvam.ai on 2026-12-10 (no audio auditioned), plus what I measured while building. Re-check the docs if more than a few months old.

## Request (`POST https://api.sarvam.ai/text-to-speech`, header `api-subscription-key`)

Used in a worked 22 s piece (works; `tts.mjs` in the template builds this from `video.config.json`):

```json
{
  "text": "...",
  "language_code": "en-IN",
  "model": "bulbul:v4-flash",
  "speaker": "shubh_en_narration",
  "pace": 1.3,
  "temperature": 0.5,
  "speech_sample_rate": 48000,
  "output_audio_codec": "wav",
  "enable_preprocessing": false
}
```

| Param | Notes (from the docs, per the research) |
|---|---|
| `language_code` | The REST field is `language_code`. `target_language_code` appears only in the Python SDK websocket config |
| `model` | `bulbul:v4-flash` (launched 13 Oct 2026, recommended for new work, about ₹2 per 1,000 characters) or `bulbul:v3` (still works on this API, about ₹3). Omitted = v3 |
| `speaker` | Model-specific; a mismatch returns 400. `shubh` does NOT work on v4; v4 uses names like `shubh_en_narration`. v3 English suggestions: `ratan`, `ishita` |
| `pace` | 0.5 to 2.0. Measured here: it stops helping around 1.3 |
| `temperature` | 0.01 to 1.0 (default 0.6). 0.5 used; higher is more expressive but can add artifacts |
| `speech_sample_rate` | up to 48000 on REST. Whether 48k is audibly better than 24k was not tested |
| `text` | 1 to 2,500 characters |
| unknown fields | silently ignored, so typos fail quietly. No `seed` parameter seen |

Response: `{ request_id, audios: [base64 wav] }`. No word timestamps. No SSML.

## Speakers (v4)
Candidates from the docs' style labels: `shubh_en_narration_gentle`, `shubh_en_narration`, `sarang_en_narration`, `girish_en_documentary`; female: `simran_en_narration`, `aparna_en_edtech`. The docs publish no per-voice descriptions.
Measured (single takes, pace 1.3, before the speed-up): `shubh_en_narration_gentle` 26.9 s, `shubh_en_narration` 26.2 s, `sarang_en_narration` 26.1 s. The gentle voice was only about 3% longer, which is within what take-to-take variation could explain, so I cannot say the voice itself was the slow part. I switched to the non-gentle voice anyway and did not compare how they sound.

## Writing the script
- Short sentences, one idea each. Docs say formatting matters more than parameter tweaks.
- `,` short pause, `.` sentence end, a line break is a paragraph-length pause. **Join lines with spaces** for a Short; use a line break only where you want a breath.
- Spell numbers out ("sixty four", "ten milliseconds", "a quarter") and keep `enable_preprocessing` false. (The docs allow printed numbers with preprocessing on instead; do not mix.)
- Acronyms: "CPU" came out as letters, which is right here; STT transcribes it "C P U". Brand names: the docs prefer a pronunciation dictionary (`POST /text-to-speech/pronunciation-dictionary`, then `dict_id`) over respelling. "Vercel" was transcribed back as "Versal", which is how it is spoken, but I did not listen to confirm.
- Budget: **about 3.3 words per second after the speed-up**, so 20 s is about 66 words. The final script was 74 words for 21.76 s.

## Speed and loudness (ffmpeg)
Order in the filter chain: `silenceremove` (trim gaps over 0.2 s down to 0.16 s) then `atempo` 1.15 (pitch preserving), then two-pass `loudnorm` to -14 LUFS / TP -1.5, then `adelay` 0.1 s and `apad` 1.2 s (the video has a short tail). The research advised against `atempo`; I used a mild 1.15 because pace plateaued. Lower `tempo` in `video.config.json` if the voice sounds rushed (1.08 is the first thing to try).

Measured iterations (one worked piece):

| Script | Voice | Pace | Tempo | Result |
|---|---|---|---|---|
| about 58 words, line breaks | gentle | 1.0 | none | 28.6 s |
| 45 words, line breaks | gentle | 1.1 | none | 21.3 s (about 2.1 words/s, felt slow) |
| 74 words, spaces | gentle | 1.25 / 1.3 | none | 25.4 s / 26.9 s (higher pace gave a longer take: takes vary) |
| 74 words | `shubh_en_narration` | 1.3 | none | 26.2 s |
| 74 words | `sarang_en_narration` | 1.3 | none | 26.1 s |
| 74 words | `shubh_en_narration` | 1.3 | 1.15 | **21.76 s** (3.4 words/s) |

## Word timings
TTS gives none. Run the finished wav through speech-to-text:

```
POST https://api.sarvam.ai/speech-to-text   model=saaras:v4  mode=verbatim  language_code=en-IN
                                            timestamp_granularity=word  file=@voice.wav
```
Limits: REST 30 s per request. Returns `words: [{text, start, end}]` (start/end can be null). About ₹0.49 per minute.

STT re-spells, so align to the script: normalise both to lowercase letters and digits, run LCS over characters, and give each script word the start of its first matched character and the end of its last. Unmatched words are estimated from the previous word and listed in `timing.json.estimated`. In the worked piece, the transcript differed ("don't" to "do not", "CPU" to "C P U", "Render's" to "renders", "Vercel" to "Versal") and all 74 script words still got times.

Single pass versus one request per scene: single pass keeps tone consistent (used). Per-scene gives exact boundaries but energy can drift between clips (expectation, not measured).

## Sources
https://docs.sarvam.ai/api-reference/text-to-speech/convert, .../api/api-guides-tutorials/models/bulbul, .../text-to-speech/best-practices, .../text-to-speech/bulbul-v3-best-practices, .../text-to-speech/voices, .../text-to-speech/pronunciation-dictionary, .../speech-to-text/how-to/word-level-timestamps, https://www.sarvam.ai/blogs/bulbul-v4-flash

---
name: short-video-pipeline
description: >-
  Theme-independent, reproducible production pipeline for short (~20 s) vertical
  explainer videos: script to narration (Sarvam TTS) with word-level timings
  (speech-to-text plus alignment), scenes written as pure functions of one
  seekable time value (React + Framer Motion), frame-exact export with Puppeteer
  and ffmpeg, and automated gates. Includes a workflow that marks every stage as
  human, AI, paid API or deterministic. Use when you need to turn a script and a
  set of scenes into a synced MP4, or to run, audit or automate that workflow.
  It does not decide how the video looks; pair it with any theme.
---

# short-video-pipeline

Self-contained. Nothing here depends on a particular project, theme or other skill. A visual theme is optional (any theme or none); the only interface is the contract below.

## Contract

| Piece | Shape |
|---|---|
| Scenes | `export function Short({ time })`: `time` is a framer-motion `MotionValue` holding seconds. Render a 1080x1920 SVG/DOM that is a **pure function of `time`**. No wall-clock animation |
| Word timings | `src/timing.json`: `{ duration, words: [{ text, start, end }], ... }`, seconds, one entry per script word in order |
| Settings | `video.config.json`: `{ script: [lines], speaker, pace, tempo, model, lead, tail }` |
| Audio | `public/audio/voice.wav` (loudness-normalised) |
| Export | `out/short.mp4` (h264 yuv420p, BT.709 limited range, 1080x1920, 30 fps, aac) |

## Use it

```bash
cp -R "<this skill>/assets/template" my_short && cd my_short && npm install
node scripts/render.mjs --stills 0.6,2.6,4.8     # works at once on sample data
node scripts/tts.mjs --dry                       # prints the request and expected length, no API call
node scripts/tts.mjs                             # PAID, needs SARVAM_API; refuses to overwrite existing audio
npm run pipeline                                 # gates, render, gates, contact sheet (no API calls)
node scripts/pipeline.mjs --list                 # all stages, runnable or manual
```

Needs: Node 20+, `ffmpeg` and `ffprobe` on PATH, Google Chrome (set `CHROME_PATH` if it is not the macOS default), `SARVAM_API` in the environment or in a `.env` here or in any parent folder.

## Workflow (also in `assets/template/workflow.json`)

| Stage | Kind | Notes |
|---|---|---|
| brief | human | one-sentence promise, length |
| facts | ai | WebSearch for leads only; every number needs an official-page quote, URL and date |
| script | ai | about 3.3 words per second after speed-up (66 words for 20 s); spell numbers out; short sentences |
| **tts** | **api** | **not repeatable.** Generate, review, freeze `voice.wav` and `timing.json` |
| gate-audio | deterministic | duration range, monotonic timings, no clipping, wav matches timings |
| cues | ai | map script word indexes to scene cues and caption line starts |
| gate-cues | deterministic | indexes exist, order non-decreasing, caption breaks increasing |
| scenes | ai / human | any theme; pure functions of `time` |
| stills | deterministic | look at frames mid-transition |
| render | deterministic | frame-exact: same inputs give a byte-identical file (measured) |
| gate-video | deterministic | codec, pixel format and range, size, fps, duration, loudness |
| contact-sheet | deterministic | 12 frames in one image |
| review | human | listen; check on a phone; check every number |

## Principles that keep it reproducible

1. **One clock.** All animation derives from `time`. Export seeks it; preview drives it from the audio element.
2. **Freeze the one random step.** TTS has no seed. After approval, never regenerate by accident (`tts.mjs` refuses without `--force`).
3. **Cues come from words, not seconds.** Look times up from `timing.json` by script word index so they follow the audio.
4. **Gates, not eyes, for everything measurable.** A gate caught a wrong pixel format that visual review had missed.
5. **Capture lossless, tag explicitly.** PNG frames, then BT.709 limited range with tags.
6. **Facts are inputs with provenance.** Source URL, quote, date read.

## Where to look

| File | Read it for |
|---|---|
| `references/narration-and-timing.md` | Sarvam TTS/STT settings, speakers, script-writing rules, speed and loudness chain, alignment, measured results |
| `references/export-and-determinism.md` | Architecture, why it is deterministic, the evidence, what is still random, hardening backlog |
| `references/pitfalls.md` | Failures met in practice and their fixes |
| `assets/template/` | Working starter, tested from a clean copy |

## Limits

- Narration uses Sarvam (English, `en-IN`). Another TTS needs a different `tts.mjs` but the same `timing.json`.
- Tested on macOS with Chrome. Linux and Windows: untested, set `CHROME_PATH`.
- Never listened-to audio is unverified audio: always review by ear.

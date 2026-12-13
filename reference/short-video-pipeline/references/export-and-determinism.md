# Export architecture and determinism

## Architecture

```
one MotionValue `time` (seconds)
   |  useTransform / keyframes   every property is a pure function of time
   v
SVG scene tree (framer-motion components)
   |  live preview: time <- audio.currentTime
   |  export:       window.__seek(t) -> wait 2 animation frames -> PNG screenshot (Puppeteer)
   v
PNG frames -> ffmpeg (scale to BT.709 limited range, yuv420p, h264 CRF 17) + voice.wav (aac 192k)
   v
out/short.mp4
```

Why not Framer Motion's own `animate`, springs or layout animations: they run on the wall clock, so a frame-by-frame export would not match the preview and two exports would differ. Remotion is the usual alternative: it is frame-based, but then Framer Motion's declarative API cannot drive the picture.

Hooks in `main.jsx`: `window.__seek(t)` sets `time`, then awaits two animation frames; `window.__ready` turns true after `src/fonts.js`'s fonts load. `?render=1` removes the audio player and scaling.

## Export details that mattered

- Capture **PNG** (lossless). JPEG screenshots made ffmpeg tag the result `yuvj420p` (full range), which some players mis-render.
- Convert with `scale=out_color_matrix=bt709:out_range=tv,format=yuv420p` and tag `-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv`.
- `-shortest` ends the file at the audio's end; the audio has a short tail so the final frame holds.
- The render script exits non-zero on any page error (console error, exception).

## Evidence

Two exports of the same source, audio and timings: per-frame hashes identical, audio hash identical, file MD5 identical. So after the voice is frozen the entire video is reproducible. (Measured once, on one machine; cross-machine reproducibility was not tested and depends on Chrome and ffmpeg versions.)

## What is still random

| Step | Why | Pin |
|---|---|---|
| Research, script, scene authoring (LLM or human) | not repeatable | save outputs as documents |
| TTS | no seed parameter; takes differ (a higher pace even produced a longer take) | freeze audio and timings; `--force` guard |
| STT | not tested twice | frozen with `timing.json` |
| Post-processing (speed, loudness) | deterministic given the same raw wav (expected, not re-tested) | keep `raw_*.wav` |
| Alignment, gates, render | deterministic | none needed |

## Hardening backlog (ordered by value)

| # | Item | Status in the template |
|---|---|---|
| 1 | Refuse to overwrite audio and timings without `--force` | done |
| 2 | Gates for audio, cues, video | done |
| 3 | Settings in one config file | done (`video.config.json`) |
| 4 | Marker-based cues (`{turns}` in the script) instead of word indexes | not done: editing one word shifts later indexes |
| 5 | Automated overflow check: Puppeteer `getBBox()` of every text against the safe area | not done |
| 6 | Transcript-versus-script word error rate with an allow-list of brand names | not done |
| 7 | Golden frame hashes of key frames | not done (cheap, since render is deterministic) |
| 8 | `facts.json` with source, quote, date; gate that every on-screen number is in it | not done |
| 9 | Hash of `voice.wav` in a lock file | not done |
| 10 | CI or a Makefile target running the gates | not done |

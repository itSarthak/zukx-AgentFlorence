# Pitfalls and fixes (pipeline side)

| # | Symptom | Cause | Fix |
|---|---|---|---|
| 1 | Preview and export differ; two exports differ | Wall-clock animation (`animate`, springs, layout animations, CSS transitions) | Drive everything from one MotionValue `time` |
| 2 | Possible stale frame in a screenshot | MotionValue changes apply on the next animation frame | `__seek` awaits two `requestAnimationFrame`s. (Whether one is enough was not measured) |
| 3 | Fallback font in the first frames | Webfonts load lazily | Load every face listed in `src/fonts.js` before `window.__ready` |
| 4 | Exported MP4 is `yuvj420p` | JPEG screenshots are full range | PNG frames, explicit BT.709 limited range and tags. Found by a gate, not by eye |
| 5 | Captions disagree with the voice ("Versal", "do not", "C P U") | Built from speech-to-text words, which re-spell | Align STT to the script's words by character LCS; use script text |
| 6 | Video feels slow | About 2.2 words/s. Likely line-break pauses, a slow voice, no speed-up (not isolated one by one) | Join the script with spaces, `silenceremove`, `atempo` 1.15: 3.4 words/s |
| 7 | Narration 28 s for a 20 s slot | Script too long for the pace | Count words first (about 3.3 words/s after speed-up); `tts.mjs --dry` prints the estimate |
| 8 | Re-running TTS silently changed audio and broke every cue | No seed | Guard: refuse to overwrite unless `--force` |
| 9 | Cues drift after a script edit | Cues are word indexes | Run `gate-cues`; backlog: marker-based cues |
| 10 | Crash parsing loudness JSON | ffmpeg's `loudnorm` JSON is followed by a log line | Slice from the last `{` to the last `}` |
| 11 | Search results disagreed on facts (blogs, stale pages) | Secondary sources | Use official pages; drop what cannot be verified; put the date on screen |
| 12 | `pace` above about 1.3 stops helping | API limit of behaviour | Add pitch-preserving `atempo` (1.15 used; try 1.08 if it sounds rushed) |

## Not verified
- The live in-browser preview (`npm run dev`) was never opened; only the export path was exercised.
- Pronunciation was never listened to.
- Safe areas inside the real platform UI.
- Linux and Windows.

# Pipeline template (theme independent)

```bash
npm install
node scripts/render.mjs --stills 0.6,2.6,4.8     # works at once, uses the sample src/timing.json
# edit video.config.json, then:
node scripts/tts.mjs --dry                       # shows the request and expected length, no API call
node scripts/tts.mjs                             # paid call: public/audio/voice.wav + src/timing.json (refuses to overwrite)
npm run pipeline                                 # gates -> render -> gates -> contact sheet
node scripts/pipeline.mjs --list                 # every stage: runnable or manual
npm run dev                                      # live preview, click to play (needs public/audio/voice.wav)
```

After `tts`, rewrite `src/cues.js` (cues and `BREAKS`) for your script, then replace `src/Short.jsx`.
Fonts for your theme go in `src/fonts.js`. Any theme works as long as `Short({ time })` is a pure function of `time`.
See `../../SKILL.md`.

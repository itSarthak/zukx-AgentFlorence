# QA checklist and known failure modes

## Review procedure
1. Run `node scripts/lint-theme.mjs <files>` (errors must be zero).
2. Capture frames at the **middle** of every transition and at rest, and view them side by side as a contact sheet (6 columns, each frame about 360 px wide is a good phone-size proxy).
3. Tick the list below.

## Checklist
- [ ] Background `#000000`; only palette colors; serif only.
- [ ] One diagram. It changes; it is not replaced.
- [ ] Colors keep one meaning; yellow marks the focus; one emphasis color per beat.
- [ ] Each visual change starts on the word that causes it.
- [ ] No leftover state from the previous beat (shapes still lit, labels still up).
- [ ] No text wider than its container or than x 80 to 1000; nothing essential in the bottom 300 px.
- [ ] Smallest meaningful text at least 34 px.
- [ ] Every number is sourced and dated, or labelled illustrative. Exaggerated visuals are stated.
- [ ] Final answer held about 1.5 s.
- [ ] No reference-channel names, logos, characters, music or scripts.
- [ ] Captions show the script words, current word yellow.
- [ ] Heard the audio (if any): numbers, brand names, pace.

## Failure modes seen in practice

| Symptom | Cause | Fix |
|---|---|---|
| A previous scene's shape lingers into the next | A carried-over shape collapsed at a later cue | Make it reach its new meaning at the scene's own cue |
| Label spills out of its box | SVG text does not wrap or clip | Shorter words, smaller size, or measure the text box |
| A dot at the start of every drawn line | Round caps show at zero path length | Keep opacity 0 until the draw starts |
| Captions disagree with the voice ("Versal", "do not") | Built from speech-to-text output | Align to script words and show script text |
| Looks washed out or crushed in some players (video) | Full-range pixel format from JPEG frames | Export lossless frames and convert with an explicit limited-range BT.709 tag |
| Two exports differ | Wall-clock animation APIs in the scene | Drive everything from one seekable time value |
| Everything animates at once and feels busy | No stagger, no owner beat per object | Stagger 0.03 to 0.08 s; one moving subject per beat |
| Feels slow | Pauses between lines, long moves, low word rate | Shorter moves (see `motion.md`), join narration with spaces, aim for about 3.3 words per second |
| Reads as clutter | Too many colors or panels | Reduce to roles in `tokens.json`; remove cards, shadows, gradients |
| Tiny values invisible on a to-scale chart | Zero-width bar | Minimum 4 px and print the value |

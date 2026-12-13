# Motion grammar

## Easing

```js
// JavaScript
const smooth = (t) => t * t * t * (10 + t * (-15 + 6 * t));   // 6t^5 - 15t^4 + 10t^3
const linear = (t) => t;
const thereAndBack = (t) => smooth(1 - Math.abs(2 * t - 1));  // pulses
const clamp01 = (v) => Math.min(1, Math.max(0, v));
const progress = (t, start, dur) => smooth(clamp01((t - start) / dur));
```
```python
# Python
def smooth(t): return t*t*t*(10 + t*(-15 + 6*t))
```
```css
/* CSS approximation, fitted numerically, max error 0.008, no overshoot */
transition-timing-function: cubic-bezier(0.5, 0, 0.5, 1);
```
Do not use `ease-in-out` presets or spring physics for the main moves; springs add overshoot that this look does not have.

## Move vocabulary (names from Manim, how to do them here)

| Move | Use for | Implementation | Duration |
|---|---|---|---|
| Create | a line, outline, curve | stroke-dash draw-on (path length 0 to 1) | 0.3 to 1.0 s |
| Write | headings, labels, equations | per glyph: stroke then fill, staggered | 0.3 to 0.9 s |
| Transform | one shape becoming another | interpolate geometry and color between keyframes | 0.35 to 0.8 s |
| Grow from point | a dot, arrow or square appearing | scale 0 to 1 from its anchor | 0.2 to 0.25 s |
| Fade in with shift | a label arriving | opacity 0 to 1 and 24 px rise | 0.25 to 0.35 s |
| Indicate / Flash | drawing the eye | yellow ring shrinking onto the object, or a one-time color change to yellow | 0.35 s |
| Cross-fade | scene change | opacity | 0.18 s |

Manim's own defaults are about 1 s per move. A 20 s piece cannot afford that, so every move is shortened to the ranges above; keep the same grammar.

## Choreography rules

1. **Stagger, never simultaneous.** Siblings start 0.03 to 0.08 s apart; grids stagger along a diagonal (`(col + row) * 0.035`).
2. **One thing moves at a time for the eye.** Background elements fade or hold while the subject moves.
3. **Cause, then effect.** A change begins on the word (or caption) that explains it, leading it by 0.1 to 0.2 s. Numbers appear on the word that says them, not before.
4. **Overlap, do not sequence.** The new scene begins fading in as the old one ends (0.18 s).
5. **Collapse state at the cue.** A shape carried across scenes must complete its change at the new scene's cue.
6. **Hold.** After the last change, hold the answer about 1.5 s.
7. **Steady camera.** Zoom by morphing the subject (66 px to 320 px over 0.45 s while the context fades).
8. **Linear only when it is real.** A playhead sweeping at constant speed, a counter counting simulated seconds.
9. **Exaggerate honestly.** If a visual is stretched to be visible (a 10% duty cycle drawn as 35%), keep a number on screen that is true and say so in notes.

## Sync to narration (optional)

If word timings `[{text, start, end}]` exist (from any aligner), name each cue after the word that triggers it and look the time up by index; never hard-code seconds. Start scene changes at `word.start - 0.1`; numbers at `word.start`. Align the aligner's output to the script's own words (speech-to-text re-spells: "don't" becomes "do not", brand names change) so captions use script text.

## One clock

If the piece will be exported frame by frame, drive every property from a single time value (a pure function of time). Do not use wall-clock animation APIs (CSS transitions, spring libraries, layout animations): they cannot be seeked, so two exports will differ. A live preview can set the same time value from a media element's current time.

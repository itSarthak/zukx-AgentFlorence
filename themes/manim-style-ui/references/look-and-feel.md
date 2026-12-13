# Look and feel: what it is, why, and what to keep in mind

Labels used below: **Verified** = read in the open Manim or channel source. **Observed** = seen in frames of official Shorts. **Decision** = a design choice made while building a worked piece, not a fact about the reference.

## 1. What the reference looks like (Observed)

Frames from three official Shorts show: black backgrounds, white serif labels, spare diagrams, and color that tells you where to look. One uses coral dots inside cyan outlines with translucent fills. One draws a cyan boundary, pale chords, then warm glowing intersections with a matching count. One highlights selected numbers in teal and moves them into a compact grid. A short heading sits above one dominant diagram with generous black space between them. The sampled frames had no persistent burned-in speech captions.

Sources: https://www.youtube.com/shorts/QLu_ZsRc_G0, https://www.youtube.com/shorts/wGffBCfrAsE, https://www.youtube.com/shorts/4h5BEALuh44

## 2. Where the numbers come from

| Thing | Value | Status |
|---|---|---|
| Channel background | `#000000` | Verified, https://github.com/3b1b/videos/blob/master/custom_config.yml |
| Channel text font | CMU Serif, centered; math in LaTeX Computer Modern | Verified, same file |
| Stock ManimGL background / stroke / fill | `#333333` / `#DDDDDD` / `#888888` (we use black, not the stock gray) | Verified, https://github.com/3b1b/manim/blob/master/manimlib/default_config.yml |
| Palette swatches (BLUE_C `#58C4DD`, BLUE_E `#1C758A`, TEAL_C `#5CD0B3`, GREEN_C `#83C167`, YELLOW `#FFFF00`, GOLD_C `#F0AC5F`, RED_C `#FC6255`, MAROON_C `#C55F73`, PURPLE_C `#9A72AC`, PINK `#D147BD`, GREY_B/C/D `#BBBBBB/#888888/#444444`) | as listed | Verified in `default_config.yml` |
| Easing `smooth` = `6t^5 - 15t^4 + 10t^3` | | Verified, https://github.com/3b1b/manim/blob/master/manimlib/utils/rate_functions.py |
| Default move durations (Create 1 s, Write 1 to 2 s, Transform 1 s, Indicate 1 s, scale 1.2) | | Verified, files under https://github.com/3b1b/manim/tree/master/manimlib/animation |
| Color roles (yellow = focus, red = negative, ...) | | Decision |
| Sizes, positions, shortened durations | | Decision, see `tokens/tokens.json` |

Manim Community's `smooth` is a different sigmoid; use the explicit quintic to match ManimGL.

## 3. Principles (what to keep in mind while generating)

1. **The diagram is the argument.** One object stays on screen and changes; the viewer follows one thing instead of reading many slides.
2. **Color is grammar, not decoration.** Each color has one meaning for the whole piece. If you need another, use an existing hue at lower opacity, not a new hue.
3. **A "you" the viewer can track.** One emphasis color (yellow) marks the thing that matters right now, in every scene, and the word being spoken in the captions.
4. **Stroke first.** Things appear as outlines being drawn, then fill. It reads as "being constructed" and gives the eye a path to follow.
5. **Motion explains.** Nothing moves unless the narration causes it. Easing is `smooth`; only constant-speed things are linear.
6. **Quiet space.** Generous black between heading, diagram, readout. No panels, cards, shadows, gradients, icons.
7. **Honest numbers.** Illustrative values are labelled ("typical", "example"); sourced values carry a date.
8. **Hold the answer.** The last frame (a one-line conclusion or a to-scale comparison) stays about 1.5 s.
9. **Small text is a bug.** Nothing meaningful below about 34 px on a 1080-wide canvas.
10. **Style, not impersonation.** Palette hex codes and easing formulas are open source; names, logos, characters, music and scripts are not.

## 4. What it deliberately is not

No pi-creature or any mascot, no logo bumper, no channel name or wordmark, no stock music or reference audio, no camera moves for their own sake, no particles, no gradients, no drop shadows, no sans-serif, no rounded "card" UI, no emoji. (Reference characters and branding: https://github.com/3b1b/videos/blob/master/custom/characters/pi_creature.py, https://www.3blue1brown.com/about/)

## 5. Do / Don't

- Do keep one diagram in view, give colors persistent meaning, let motion show what changed, and check final holds and text size on a phone-sized view.
- Don't animate everything at once, cover geometry with captions, change what a color means mid-piece, or leave state from the previous beat on screen.

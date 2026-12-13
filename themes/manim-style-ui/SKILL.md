---
name: manim-style-ui
description: >-
  A portable visual theme and component grammar for explainer animations in the
  style of 3Blue1Brown / Manim: pure black canvas, Computer Modern serif text, a
  handful of meaningful colors, and ONE diagram that transforms as the story
  progresses. Ships design tokens (JSON + CSS), component and motion specs, a
  storyboard procedure, a QA checklist, a self-contained visual gallery, an
  optional React + Framer Motion reference implementation and a theme linter.
  Use when asked to design, generate, restyle or review a 9:16 explainer Short,
  an animated diagram, or any UI in this look. Stack-agnostic; needs no other
  files.
---

# manim-style-ui

A self-contained look-and-feel. Everything needed is in this folder; nothing depends on any project, API, or other skill. Style inspiration only: never use the reference channel's name, logo, pi-creature characters, scripts, footage or music.

## What you get

| Need | File |
|---|---|
| Exact colors, type scale, layout coordinates, motion numbers (data) | `tokens/tokens.json`, `tokens/theme.css` |
| See the look in a browser, no build step | `assets/gallery.html` (open it; `?t=SECONDS` freezes a moment) |
| Why it looks like this, what to keep in mind, what not to copy | `references/look-and-feel.md` |
| Component specs (anatomy, parameters, timing), technology-neutral | `references/components.md` |
| Motion grammar, easing in JS / Python / CSS, choreography rules | `references/motion.md` |
| Canvas, regions, safe zones, other aspect ratios | `references/layout.md` |
| Turn an idea into a transforming diagram, state table template | `references/storyboard.md` |
| Review checklist and known failure modes | `references/qa-checklist.md` |
| Working React + Framer Motion implementation of the components | `assets/impl-react-framer/` |
| Automatic check that a file follows the theme | `scripts/lint-theme.mjs` |

## The look in ten rules

1. **Pure black background** `#000000`. An optional faint number-plane grid (`#1C758A` at 16%, 72 px) may sit behind everything; nothing brighter.
2. **Computer Modern serif** for all text (KaTeX_Main / CMU Serif). One family only, captions included. Italic for taglines, notes and the question mark.
3. **Few colors, each with a persistent meaning for the whole piece.** One emphasis color per beat. Yellow means "the thing that matters now" (you, the current word). Roles are in `tokens.json`.
4. **One dominant diagram, always on screen.** It transforms (splits, merges, shrinks, slides) instead of cutting to new slides. Objects appear when they are named.
5. **Outline first, then fill.** Strokes draw themselves, text writes stroke-then-fill, color floods in last.
6. **Every change starts on the spoken (or read) word that causes it,** leading it by 0.1 to 0.2 s.
7. **Ease with `smooth`**: `6t^5 - 15t^4 + 10t^3` (CSS: `cubic-bezier(0.5, 0, 0.5, 1)`). Linear only for genuinely constant motion.
8. **Steady camera.** Zoom by morphing the object. No pans, parallax, particles, gradients, shadows.
9. **Vertical stack on 1080x1920:** heading y 260 to 430, diagram y 520 to 1130, readout y 1180 to 1380, captions y 1420 to 1500; content inside x 80 to 1000; bottom 300 px kept clear.
10. **Captions are the script, fixed in place;** the word being spoken turns yellow.

## How to generate something in this style

1. Read `references/storyboard.md`. Write the **state table first** (beat, line, what the diagram does, colors, readout). Do not write code before it exists.
2. Choose the **unit** the whole piece is measured in (one core, one hour, one apple) and draw it as the first object on screen. Every later object is that unit split, grouped or scaled.
3. Assign colors by **role** (`tokens.json` `color.roles`). Write the assignment down once; never change it mid-piece.
4. Build with the components in `references/components.md` (or copy `assets/impl-react-framer/`). Pull sizes and positions from `tokens.json`; do not invent new ones.
5. Run `node scripts/lint-theme.mjs <your files>`. Fix errors.
6. Review **mid-transition frames**, not only resting frames, against `references/qa-checklist.md`.

## Inputs this skill expects from whoever calls it (all optional except the first)

- The idea or script to explain.
- A canvas size (default 1080x1920). Other sizes: `references/layout.md`.
- Optional word timings `[{text, start, end}]` in seconds, from any aligner, if visuals must follow narration.

## Outputs it can produce

A storyboard state table, scene code in any stack, static SVG or PNG diagrams, restyled existing UI, or a review of someone else's output. It does not synthesise voice or export video: use whatever narration and export tooling you have. Nothing here requires any.

## Honest limits

- Validated on 9:16 explainer Shorts. Other canvases and non-video UI are extrapolations.
- Colors and easing are from open Manim source; the roles, sizes, layout and durations are design decisions made while building one worked piece.
- The gallery and linter were tested in headless Chrome and Node; the Framer Motion implementation was exercised through a frame-by-frame export, not an interactive player.

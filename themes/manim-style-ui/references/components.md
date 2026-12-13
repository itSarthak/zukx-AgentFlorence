# Components (technology-neutral spec)

Each component is described by what it looks like, its parameters and its timing, so it can be built in any stack. `assets/impl-react-framer/anim.jsx` is one implementation; `assets/gallery.html` is another (vanilla SVG). All times are seconds relative to the piece's clock; all sizes are px on a 1080x1920 canvas. Values come from `tokens/tokens.json`.

## 1. Primitives

| Component | Looks like | Parameters | Timing |
|---|---|---|---|
| **Stage** | Black canvas, optional faint grid | grid on/off | none |
| **Write** | Heading or label whose glyphs are outlined, then filled, left to right | text, x, y, size, color, italic, start, duration, optional end | 0.28 s per glyph window, 0.3 to 0.9 s per string. Stroke fades out while fill fades in |
| **Draw** | A stroke that draws itself along its path | path, color, width, start, duration | 0.3 to 1.0 s. Invisible before `start` (round caps otherwise leave a dot) |
| **Pop** | Object scales from its own center 0 to 1 while fading in | start | 0.2 to 0.25 s; stagger siblings 0.03 to 0.08 s |
| **Show** | Fade in with a 24 px rise; optional fade out | from, to | 0.25 to 0.35 s in, 0.25 s out |
| **Scene** | Group that cross-fades in and out; hidden scenes take no layout | from, to | 0.18 s. Overlap the end of the old scene with the start of the new one |
| **Morph** | Any numeric property (position, size, opacity, color) moving between keyframes | list of (time, value) | 0.35 to 0.8 s between keys, ease `smooth` |
| **Focus ring** | Yellow circle that shrinks onto its target and settles | center, from-radius to-radius | 0.35 s, 7 px stroke |
| **Sweep** | A playhead or counter moving at constant speed | range, start, end | linear, as long as the story needs |

## 2. Composites (text blocks)

| Component | Anatomy |
|---|---|
| **Title** | `Write` heading at baseline y 330 in the scene's color (100 px, 80 px if it is longer than about 18 characters) plus an italic gray tagline at y 410 (44 px), tagline fades in 0.12 s after the heading starts |
| **Readout** | Three lines, centered: big value at y 1235 (80 px, scene color), plain-words line at y 1305 (46 px, white), small caveat at y 1362 (37 px, italic gray). Fades in with the moment the value is said |
| **Captions** | One line at baseline y 1475, 54 px white; the word being spoken turns yellow; the line changes at phrase boundaries; text is the script, not a transcript |
| **Footer** | Optional 26 px `#444444` line at y 1590 for a source or date; sits in the bottom clear zone, treat as non-essential |

## 3. Diagram patterns that recur

1. **One object, many meanings.** A single square is the unit. It splits into tenths, regroups into quarters, collapses into a cell of a grid, doubles. The viewer never loses the object.
2. **Set to set morph.** N shapes in one arrangement fly to N slots of another arrangement while more shapes pop in around them (laptop 8 squares to server 64 squares).
3. **Zoom by morphing.** The marked item grows from its small size to fill the center; everything else fades. No camera.
4. **Crowd and "you".** A grid filled with slivers in the `crowd` colors; one sliver in yellow with a focus ring and a leader line labelled "you".
5. **Timeline with a playhead.** N equal slots; the box above takes the color of the slot under the playhead and states who is active.
6. **Simulated time.** Map the viewer's time to a faster story time (10 simulated seconds in about 1.3 real seconds) and derive both bars and counters from that one value. State plainly if the visual exaggerates something.
7. **Bars to scale.** Width proportional to the value, minimum 4 px so tiny values stay visible, value label follows the bar end, one comparison overlay (outlined units) for the punchline.
8. **Struck-out word.** Write it, then Draw a thick red diagonal over it before the next phrase.
9. **Chip with pins.** Square outline with short thick lines on each side; slots inside light up in turn.
10. **Stage handoff.** The shape that carries into the next scene must take on its new meaning at the next scene's cue, not later.

## 4. State rules

- A color never changes meaning inside one piece.
- Every object has an owner beat: it appears with the line that names it and leaves (or is explicitly kept) when that beat ends.
- Highlighting is by color or a ring, not by boxes, arrows with labels, or glows.
- At most one emphasis color per beat.

## 5. Sizing quick table

Hook 92 / Title 100 (80) / Tagline 44 / Readout 80, 46, 37 / Label 48 / Caption 54 / Footer 26 / minimum meaningful 34. Squares in the main diagram about 580 px; focus ring 58 to 68 px radius settled.

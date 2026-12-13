# Layout

Canvas **1080 x 1920** (9:16), origin top left, y grows down. All text is centered on x = 540 unless it labels a bar or a row.

```
y    0 +------------------------------+
       |   (top margin, platform UI)  |
  260  |  HEADING   baseline 330      |   hook 92 px, or title 100 px (80 if long)
       |  tagline   baseline 410      |   italic, gray, 44 px
  430  |                              |
  520  |  +------------------------+  |
       |  |                        |  |
       |  |   DIAGRAM  (about 580  |  |   one dominant object, x 240..820 for the main square
       |  |   px square, or a      |  |   or full width x 80..1000 for bars and timelines
       |  |   full-width strip)    |  |
 1130  |  +------------------------+  |
 1180  |  READOUT  big   baseline 1235|   80 px, scene color
       |           small baseline 1305|   46 px, white
       |           note  baseline 1362|   37 px, italic gray
 1420  |  CAPTION        baseline 1475|   54 px, spoken word yellow
 1500  |                              |
 1590  |  footer (optional, 26 px)    |   below the safe zone: never put anything essential here
       |  bottom 300 px kept clear    |   platform buttons and descriptions overlay this area
 1920  +------------------------------+
```

Content horizontally inside **x 80 to 1000**. Center of mass slightly left of 540 is fine (side buttons on the right).

## Rules

- One diagram region. Never two competing diagrams.
- Readout and caption never overlap the diagram; leave at least 40 px of black between regions.
- Text does not wrap or clip in SVG: measure or shorten. A 58 px label needs about 30 px per character.
- Long headings: drop from 100 to 80 px before splitting into two lines; two-line hooks use 92 px with baselines 300 and 405.
- Number-plane grid, if used: 72 px cells, `#1C758A` at 16% opacity, behind everything.
- Keep a persistent location for the "you" or focus element across scenes, or move it by a visible morph.

## Other canvases (extrapolation, not validated)

Express sizes as a fraction of canvas width (size / 1080) and regions as fractions of height:

| Region | Fraction of height (9:16 values) |
|---|---|
| Heading baseline | 0.17 to 0.21 |
| Diagram | 0.27 to 0.59 |
| Readout | 0.61 to 0.72 |
| Caption baseline | 0.77 |

For 16:9 (1920x1080) put heading in the top 20%, diagram in the middle 55% (wide strips suit it), readout and captions in the bottom 25%, and keep font sizes at least 34/1080 of the canvas width. Re-check legibility at the size the piece is actually viewed.

## Safe zones

Platform overlays vary by device. Treat x 80 to 1000, y 220 to 1500 as the area for anything that must be read, and verify the final export inside the target app. See https://support.google.com/youtube/answer/16215842 for the platform's own guides.

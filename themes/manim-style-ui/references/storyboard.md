# From idea to a transforming diagram

Do this before writing any code. The output is a **state table**: one row per beat saying what is said, what the diagram does, and which colors mean what.

## Procedure

1. **State the promise** in one sentence a viewer could repeat ("a free server gives you a slice of a CPU, not a CPU").
2. **Pick the unit.** The one thing everything is measured in (one core, one hour, one apple). Draw it first. Every later object is that unit split, grouped, scaled or repeated.
3. **Choose the arc** (about 20 s):

| Time | Beat | Rule |
|---|---|---|
| 0 to 3 s | Hook | Diagram on screen from frame 1. One concrete claim or question. No logo, no preamble |
| 3 to 9 s | Anchor | Familiar thing first, then the unfamiliar thing. Morph one into the other |
| 9 to 15 s | Mechanism and consequence | Zoom into one unit and show how it works; then show the consequence as a race or comparison |
| 15 to 19 s | Cases | Same unit, one sentence per case, one color per case |
| 19 to 22 s | Payoff | Everything to scale on one chart, plus one comparison back to the anchor, held for about 1.5 s |

4. **Assign color roles once** (`tokens.json` `color.roles`): focus (yellow) is the viewer's tracking element; primary (blue) the main object; positive, negative, selection, time as needed. Write the assignment at the top of the table.
5. **Fill the state table** (template below). Keep each line of narration to one idea.
6. **Check the budget.** Spoken pace for a Short is about 3.3 words per second; 20 s is roughly 66 words. Count before recording or generating audio.
7. **Check every number.** Sourced numbers need a source and a date (put the date on screen). Illustrative numbers get a label ("typical", "example").

## State table template

| # | Time | Line (spoken) | Diagram does | New objects | Removed or kept | Colors (role) | Readout (big / small / note) |
|---|---|---|---|---|---|---|---|
| 1 | 0.0 | "..." | chip draws, question mark | chip, `?` | | blue outline, white | none |
| 2 | 3.3 | "..." | squares pop in, labelled | 8 squares | `?` removed | blue | 8 cores / 1 user: you / typical laptop |

Rules for the table:
- Every row names what **appears**, what **leaves**, and what **carries over**. Carry-overs must change meaning on the row's cue.
- Each cue is the first word that causes the change.
- No row has two moving subjects.

## Worked example (abstract)

Promise: "A free tier gives you a tenth of one machine's core."
Unit: one square = one core.
Beats: question over a chip, then 8 squares (a laptop), then 64 squares (a server) with other people's colored slivers and one yellow sliver "you", then zoom into one square: a 10-slot timeline with a sweeping playhead where only one slot is yours, then a race where a 1-second job takes 10, then the same square quartered (a quarter share), then a 24 x 30 grid with 4 cells lit (4 hours of 720), then two full squares (two whole cores), then bars to scale next to the laptop's 8.
Every object is the unit, split or repeated; yellow always means "you / yours".

## Failure modes to avoid in the plan

- Two ideas in one sentence.
- A new unit halfway through.
- A scene that needs the previous scene's picture but replaces it.
- A color that means two things.
- Payoff that introduces a new number.

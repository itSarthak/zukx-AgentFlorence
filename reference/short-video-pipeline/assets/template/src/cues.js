import timing from "./timing.json";

// Cue times come from the narration, looked up by SCRIPT WORD INDEX (timing.json aligns 1:1 with the
// script's words, punctuation stays attached to the word). Name each cue after the word that triggers
// it and start 0.1 to 0.2 s early so the picture leads the voice. Keep cues in spoken order:
// `scripts/pipeline.mjs` gate-cues checks it.
const w = (i) => timing.words[i].start;

export const Q = {
  first: w(0),
  second: w(5) - 0.1, // "One idea per sentence."
  third: w(9) - 0.1, // "Spell numbers out."
};

// Script word index where each caption line begins.
export const BREAKS = [0, 5, 9];

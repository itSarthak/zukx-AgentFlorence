// Cues must name existing words, in the order they are spoken.
export function cueGate(cues, timing) {
  const problems = [];
  let previous = 0;
  for (const [name, cue] of Object.entries(cues ?? {})) {
    if (!Number.isInteger(cue?.word) || cue.word < 0 || cue.word >= timing.words.length) {
      problems.push({ message: `cue "${name}" names word ${cue?.word}; the script has words 0-${timing.words.length - 1}` });
    } else if (cue.word < previous) {
      problems.push({ message: `cue "${name}" (word ${cue.word}) is out of spoken order` });
    } else previous = cue.word;
    if (cue?.lead !== undefined && !(cue.lead >= 0 && cue.lead <= 1)) {
      problems.push({ message: `cue "${name}" needs a lead between 0 and 1 seconds` });
    }
  }
  return { gate: "cues", passed: problems.length === 0, detail: { problems } };
}

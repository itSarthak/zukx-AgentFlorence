// The same frames drawn again in another order must be identical.
export async function determinismGate(stage, times) {
  const first = [];
  for (const t of times) {
    await stage.seek(t);
    first.push(Buffer.from(await stage.screenshot()));
  }
  const problems = [];
  for (let i = times.length - 1; i >= 0; i--) {
    await stage.seek(times[i]);
    if (!first[i].equals(Buffer.from(await stage.screenshot()))) {
      problems.push({ message: `the frame at ${times[i].toFixed(2)} s differs when drawn again` });
    }
  }
  return { gate: "determinism", passed: problems.length === 0, detail: { problems, frames: times.length } };
}

// Any attempted request fails the job, whether the policy or the interceptor stopped it.
export function networkGate(stage) {
  const attempts = [
    ...stage.blocked,
    ...stage.errors.filter((e) => /Content Security Policy|violates the following/i.test(e)).map((e) => e.slice(0, 200)),
  ];
  return { gate: "network", passed: attempts.length === 0, detail: { problems: attempts.map((a) => ({ message: a })) } };
}

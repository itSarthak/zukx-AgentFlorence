// The verdict is made by the service and bound to what went in and what came out.
export const POLICY_VERSION = "1";

export function report(gates, { inputHash, outputs, engine }) {
  return {
    passed: gates.length > 0 && gates.every((g) => g.passed),
    gates,
    input_hash: inputHash,
    output_hashes: outputs,
    policy_version: POLICY_VERSION,
    engine_digest: engine,
  };
}

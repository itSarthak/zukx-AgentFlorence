// The writer is shown tokens.json, so a scene may read any name in it from the theme it is given.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";

import { Blobs } from "../blobs.mjs";
import { theme } from "../engine/theme.js";
import { runJob } from "../jobs.mjs";
import { timing } from "./helpers.mjs";

const tokens = JSON.parse(
  fs.readFileSync(path.join(import.meta.dirname, "../../themes/manim-style-ui/tokens/tokens.json"), "utf8"),
);

test("the theme has every name in the tokens", () => {
  const missing = [];
  const walk = (shown, actual, at) => {
    for (const [name, value] of Object.entries(shown)) {
      if (actual?.[name] === undefined) missing.push(`${at}.${name}`);
      else if (value && typeof value === "object") walk(value, actual[name], `${at}.${name}`);
    }
  };
  walk(tokens, theme, "theme");
  assert.deepEqual(missing, []);
});

test("a scene that reads colours the way the tokens name them renders", async () => {
  const source = `export default function Scene({ time, theme }) {
  const acc = theme.color.accent;
  return (<g><rect x={300} y={600} width={400} height={400} fill={acc[theme.color.roles.primary]} stroke={theme.color.muted} /></g>);
}
`;
  const blobs = new Blobs();
  const result = await runJob(
    {
      kind: "check",
      scene: { "Scene.jsx": blobs.put(Buffer.from(source)) },
      timings: blobs.put(Buffer.from(JSON.stringify(timing(1)))),
      cues: {},
      allowed_numbers: [],
      theme: "manim-style-ui",
    },
    blobs,
  );
  assert.deepEqual(result.report.gates.filter((g) => !g.passed), []);
});

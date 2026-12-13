// The theme's own linter, run on a copy of the submitted files. Errors fail; warnings are reported.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const THEMES = path.join(import.meta.dirname, "..", "..", "themes");

export function themeGate(files, theme = "manim-style-ui") {
  if (!/^[a-z0-9-]+$/.test(theme)) throw new Error("unknown theme");
  const lint = path.join(THEMES, theme, "scripts", "lint-theme.mjs");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "af-theme-"));
  try {
    for (const [name, source] of Object.entries(files)) fs.writeFileSync(path.join(dir, name), source);
    let output;
    try {
      output = execFileSync(process.execPath, [lint, dir, "--json", "--strict-timeline"], { encoding: "utf8" });
    } catch (error) {
      output = String(error.stdout);
    }
    const report = JSON.parse(output);
    const findings = report.findings.map((f) => ({ file: path.basename(f.file), line: f.line, level: f.level, message: f.message }));
    return { gate: "theme", passed: report.errors === 0, detail: { problems: findings.filter((f) => f.level === "ERROR"), warnings: findings.filter((f) => f.level !== "ERROR") } };
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

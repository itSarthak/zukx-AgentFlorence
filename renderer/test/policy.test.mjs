import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";

import { checkScene } from "../policy/check.mjs";

const DIR = path.join(import.meta.dirname, "../../tests/fixtures/scenes");
const read = (name) => fs.readFileSync(path.join(DIR, name), "utf8");

for (const name of fs.readdirSync(DIR).filter((n) => n.startsWith("reject_"))) {
  test(`rejects ${name}`, () => {
    const result = checkScene({ "Scene.jsx": read(name) });
    assert.equal(result.passed, false);
    assert.ok(result.problems[0].message && result.problems[0].file === "Scene.jsx");
  });
}

for (const name of fs.readdirSync(DIR).filter((n) => n.startsWith("accept_"))) {
  test(`accepts ${name}`, () => {
    assert.deepEqual(checkScene({ "Scene.jsx": read(name) }).problems, []);
  });
}

const OK = read("accept_small.jsx");

test("accepts up to five sibling helpers and checks each", () => {
  const scene = 'import { A } from "./A";\nexport default function Scene() { return <A />; }\n';
  const helper = "export const A = () => <g />;\n";
  assert.equal(checkScene({ "Scene.jsx": scene, "A.jsx": helper }).passed, true);
  const bad = checkScene({ "Scene.jsx": scene, "A.jsx": "export const A = () => window.a;\n" });
  assert.equal(bad.passed, false);
  assert.equal(bad.problems[0].file, "A.jsx");
});

test("limits file names, file count and size", () => {
  const many = Object.fromEntries(["A", "B", "C", "D", "E", "F"].map((n) => [`${n}.jsx`, "export const x = 1;"]));
  assert.equal(checkScene({ "Scene.jsx": OK, ...many }).passed, false);
  assert.equal(checkScene({ "Scene.jsx": OK, "../x.jsx": "export const x = 1;" }).passed, false);
  assert.equal(checkScene({ "Scene.jsx": OK, "a.js": "export const x = 1;" }).passed, false);
  assert.equal(checkScene({ "Scene.jsx": OK + "//".padEnd(200 * 1024, "x") }).passed, false);
  assert.equal(checkScene({ "Other.jsx": OK }).passed, false);
});

test("a scene directory holding a symlink is refused", async () => {
  const { readSceneDir } = await import("../policy/check.mjs");
  const { tmp } = await import("./helpers.mjs");
  const dir = tmp();
  fs.writeFileSync(path.join(dir, "Scene.jsx"), OK);
  fs.symlinkSync("/etc/hosts", path.join(dir, "A.jsx"));
  assert.throws(() => readSceneDir(dir), /symlink/);
});

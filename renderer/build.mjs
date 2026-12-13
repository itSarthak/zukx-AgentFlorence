// Bundles one scene with the fixed engine, entirely in memory: scene files never touch the disk.
import fs from "node:fs";
import path from "node:path";

import react from "@vitejs/plugin-react";
import { build } from "vite";

import { scenePlugin } from "./policy/resolve-plugin.mjs";

const here = import.meta.dirname;
const ENGINE = path.join(here, "engine");
const MAIN = path.join(ENGINE, "main.jsx");

export function fixtureFiles() {
  return { "Scene.jsx": fs.readFileSync(path.join(ENGINE, "fixture", "Scene.jsx"), "utf8") };
}

export const fixtureCues = () =>
  JSON.parse(fs.readFileSync(path.join(ENGINE, "fixture", "cues.json"), "utf8"));

export async function buildScene({ files, fixture = false, timing, cues }) {
  const sources = fixture ? fixtureFiles() : files;
  const data = { timing, cues: cues ?? (fixture ? fixtureCues() : {}) };
  const result = await build({
    configFile: false,
    root: here,
    logLevel: "silent",
    plugins: [scenePlugin(sources, data, ENGINE), react()],
    define: { "process.env.NODE_ENV": '"production"' },
    build: {
      write: false,
      minify: false,
      lib: { entry: MAIN, formats: ["iife"], name: "agentflorence", fileName: "bundle", cssFileName: "style" },
    },
  });
  const output = (Array.isArray(result) ? result[0] : result).output;
  const js = output.find((o) => o.type === "chunk").code;
  const css = String(output.find((o) => o.fileName.endsWith(".css"))?.source ?? "");
  return { js, css };
}

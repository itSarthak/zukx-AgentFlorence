// Bundles one scene with the fixed engine, entirely in memory: scene files never touch the disk.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

import react from "@vitejs/plugin-react";
import { build } from "vite";

const here = import.meta.dirname;
const ENGINE = path.join(here, "engine");
const MAIN = path.join(ENGINE, "main.jsx");
const SCENE = "/@scene/";
const DATA = "/@scene-data.js";
const require = createRequire(import.meta.url);

const ENGINE_MODULES = {
  "@engine/components": path.join(ENGINE, "components.jsx"),
  "@engine/theme": path.join(ENGINE, "theme.js"),
};
const PACKAGES = new Set(["react", "react/jsx-runtime", "react/jsx-dev-runtime", "framer-motion"]);

export function fixtureFiles() {
  return { "Scene.jsx": fs.readFileSync(path.join(ENGINE, "fixture", "Scene.jsx"), "utf8") };
}

export const fixtureCues = () =>
  JSON.parse(fs.readFileSync(path.join(ENGINE, "fixture", "cues.json"), "utf8"));

/** The second half of the allow-list: every import a scene makes is decided here (renderer.md). */
function scenePlugin(files, data) {
  return {
    name: "agentflorence-scene",
    enforce: "pre",
    async resolveId(source, importer) {
      if (source === "virtual:scene") return `${SCENE}Scene.jsx`;
      if (source === "virtual:data") return DATA;
      if (!importer?.startsWith(SCENE)) return null;
      if (Object.hasOwn(ENGINE_MODULES, source)) return ENGINE_MODULES[source];
      if (PACKAGES.has(source)) return require.resolve(source);
      if (source.startsWith("./")) {
        const name = [source.slice(2), `${source.slice(2)}.jsx`].find((n) => Object.hasOwn(files, n));
        if (name) return SCENE + name;
      }
      throw new Error(`imports: "${source}" is not allowed in a scene`);
    },
    load(id) {
      if (id === DATA) return `export default ${JSON.stringify(data)};`;
      if (id.startsWith(SCENE)) return files[id.slice(SCENE.length)];
      return null;
    },
  };
}

export async function buildScene({ files, fixture = false, timing, cues }) {
  const sources = fixture ? fixtureFiles() : files;
  const data = { timing, cues: cues ?? (fixture ? fixtureCues() : {}) };
  const result = await build({
    configFile: false,
    root: here,
    logLevel: "silent",
    plugins: [scenePlugin(sources, data), react()],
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

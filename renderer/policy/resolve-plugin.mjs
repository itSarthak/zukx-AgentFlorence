// The second half of the allow-list: every import a scene makes is decided again when it is resolved.
import { createRequire } from "node:module";
import path from "node:path";

const SCENE = "/@scene/";
const DATA = "/@scene-data.js";
const require = createRequire(import.meta.url);
const PACKAGES = new Set(["react", "react/jsx-runtime", "react/jsx-dev-runtime", "framer-motion"]);

export function scenePlugin(files, data, engine) {
  const modules = {
    "@engine/components": path.join(engine, "components.jsx"),
    "@engine/theme": path.join(engine, "theme.js"),
  };
  return {
    name: "agentflorence-scene",
    enforce: "pre",
    async resolveId(source, importer) {
      if (source === "virtual:scene") return `${SCENE}Scene.jsx`;
      if (source === "virtual:data") return DATA;
      if (!importer?.startsWith(SCENE)) return null;
      if (Object.hasOwn(modules, source)) return modules[source];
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

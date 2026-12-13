// The first half of the allow-list, on the parsed syntax tree (contracts/renderer.md). It narrows
// what a scene can express; the container is what limits the damage if something slips through.
import fs from "node:fs";
import path from "node:path";

import { parse } from "@babel/parser";
import traverseModule from "@babel/traverse";

const traverse = traverseModule.default ?? traverseModule;

export const LIMITS = { helpers: 5, bytes: 200 * 1024 };
const FILE_NAME = /^[A-Za-z][A-Za-z0-9_]*\.jsx$/;

const PACKAGE_NAMES = {
  react: new Set(["default", "useMemo", "Fragment"]),
  "framer-motion": new Set(["motion", "useTransform"]),
  "@engine/components": null,
  "@engine/theme": null,
};
const GLOBALS = new Set(
  "Math Number String Array Object JSON Boolean Map Set Infinity NaN undefined isNaN isFinite parseInt parseFloat".split(" "),
);
const BANNED_NAMES = new Set(
  ("constructor prototype __proto__ __defineGetter__ __defineSetter__ __lookupGetter__ __lookupSetter__ " +
    "getPrototypeOf setPrototypeOf defineProperty defineProperties getOwnPropertyDescriptor " +
    "getOwnPropertyDescriptors getOwnPropertyNames fromCharCode fromCodePoint dangerouslySetInnerHTML").split(" "),
);
const ELEMENTS = new Set(
  "g rect circle ellipse line path polyline polygon text tspan textPath defs clipPath mask marker pattern linearGradient radialGradient stop svg".split(" "),
);
const BANNED_STRINGS = new Set(["script", "iframe", "foreignObject", "canvas", "image", "img", "object", "embed", "style"]);
const BANNED_ATTRIBUTES = /^(href|xlinkHref|src|ref|animate|transition|initial|exit|variants|layout|layoutId|layoutRoot|drag.*|while.*|on[A-Z].*|action|formAction|attributeName|is)$/;
const BANNED_STYLE_KEYS = /^(animation.*|transition.*|Webkit(Animation|Transition).*|backgroundImage|content)$/;
const EXTERNAL_URL = /url\(\s*["']?(?!#)/i;

export function checkFiles(files) {
  const problems = [];
  const names = Object.keys(files);
  const add = (file, line, message) => problems.push({ file, line, message });
  if (!names.includes("Scene.jsx")) add("Scene.jsx", 0, "Scene.jsx is missing");
  if (names.length > 1 + LIMITS.helpers) add("Scene.jsx", 0, `at most ${LIMITS.helpers} helper files`);
  for (const name of names) {
    if (!FILE_NAME.test(name)) add(name, 0, "file names must be plain .jsx names");
  }
  const size = Object.values(files).reduce((sum, source) => sum + Buffer.byteLength(source), 0);
  if (size > LIMITS.bytes) add("Scene.jsx", 0, `scene files exceed ${LIMITS.bytes / 1024} KB`);
  return problems;
}

function checkSource(file, source, files) {
  const problems = [];
  // Returns nothing: babel treats a visitor's return value as an instruction.
  const fail = (node, message) => {
    problems.push({ file, line: node?.loc?.start.line ?? 0, message });
  };
  let ast;
  try {
    ast = parse(source, { sourceType: "module", plugins: ["jsx"] });
  } catch (error) {
    return [{ file, line: error.loc?.line ?? 0, message: `syntax error: ${error.message}` }];
  }
  let hasDefault = false;

  const imported = (binding) => {
    const specifier = binding?.path;
    if (!specifier?.isImportDefaultSpecifier() && !specifier?.isImportSpecifier()) return null;
    return {
      from: specifier.parent.source.value,
      name: specifier.isImportDefaultSpecifier() ? "default" : (specifier.node.imported.name ?? specifier.node.imported.value),
    };
  };

  const stringLike = (node) =>
    node.type === "StringLiteral" ||
    node.type === "TemplateLiteral" ||
    node.type === "CallExpression" ||
    (node.type === "BinaryExpression" && (stringLike(node.left) || stringLike(node.right)));

  traverse(ast, {
    ImportDeclaration(p) {
      const from = p.node.source.value;
      if (from.startsWith("./")) {
        const target = from.slice(2);
        if (!Object.hasOwn(files, target) && !Object.hasOwn(files, `${target}.jsx`)) {
          fail(p.node, `imports: "${from}" is not a scene file`);
        }
        return;
      }
      if (!Object.hasOwn(PACKAGE_NAMES, from)) return fail(p.node, `imports: "${from}" is not allowed`);
      const allowed = PACKAGE_NAMES[from];
      for (const specifier of p.node.specifiers) {
        if (specifier.type === "ImportNamespaceSpecifier") fail(p.node, `imports: namespace import of "${from}"`);
        else if (allowed) {
          const name = specifier.type === "ImportDefaultSpecifier" ? "default" : (specifier.imported.name ?? specifier.imported.value);
          if (!allowed.has(name)) fail(p.node, `imports: "${name}" from "${from}" is not allowed`);
        }
      }
    },
    ImportExpression: (p) => fail(p.node, "imports: dynamic import is not allowed"),
    Import: (p) => fail(p.node, "imports: dynamic import is not allowed"),
    ExportAllDeclaration: (p) => fail(p.node, "imports: re-exports are not allowed"),
    ExportNamedDeclaration(p) {
      if (p.node.source) fail(p.node, "imports: re-exports are not allowed");
    },
    ExportDefaultDeclaration() {
      hasDefault = true;
    },
    ThisExpression: (p) => fail(p.node, '"this" is not allowed'),
    WithStatement: (p) => fail(p.node, '"with" is not allowed'),
    MetaProperty: (p) => fail(p.node, "import.meta is not allowed"),
    ReferencedIdentifier(p) {
      if (p.isJSXIdentifier()) return;
      const { name } = p.node;
      if (BANNED_NAMES.has(name)) return fail(p.node, `"${name}" is not allowed`);
      const binding = p.scope.getBinding(name);
      if (!binding) {
        if (!GLOBALS.has(name)) fail(p.node, `global "${name}" is not allowed`);
        return;
      }
      const source_ = imported(binding);
      if (source_?.from === "react") {
        // React is only for useMemo and Fragment, whichever way it is written.
        const parent = p.parentPath;
        const member = parent.isMemberExpression({ object: p.node }) && !parent.node.computed && parent.node.property.name;
        if (source_.name === "default" && !["useMemo", "Fragment"].includes(member)) {
          fail(p.node, "only React.useMemo and React.Fragment are allowed");
        }
      }
      if (source_?.from === "framer-motion" && source_.name === "motion") {
        const parent = p.parentPath;
        if (!parent.isMemberExpression({ object: p.node })) fail(p.node, "motion may only be used as motion.<element>");
      }
    },
    MemberExpression(p) {
      const { object, property, computed } = p.node;
      if (!computed) {
        if (BANNED_NAMES.has(property.name)) fail(p.node, `"${property.name}" is not allowed`);
        if (object.name === "Math" && property.name === "random") fail(p.node, "Math.random is not allowed");
      } else if (stringLike(property)) {
        // A key built at run time could name anything, including the constructor of a function.
        fail(p.node, "computed property names may not be built from strings or calls");
      }
      if (object.name === "motion" && (computed || !ELEMENTS.has(property.name))) {
        fail(p.node, `motion.${property.name ?? "[...]"} is not an allowed element`);
      }
    },
    ObjectProperty(p) {
      const key = p.node.key.name ?? p.node.key.value;
      if (!p.node.computed && BANNED_NAMES.has(key)) fail(p.node, `"${key}" is not allowed`);
      if (!p.node.computed && BANNED_STYLE_KEYS.test(String(key))) fail(p.node, `CSS "${key}" is not allowed`);
      if (p.node.computed && stringLike(p.node.key)) fail(p.node, "computed keys may not be built from strings");
    },
    NewExpression(p) {
      if (!["Array", "Map", "Set"].includes(p.node.callee.name)) fail(p.node, "only Array, Map and Set can be constructed");
    },
    StringLiteral(p) {
      if (p.parentPath.isImportDeclaration() || p.parentPath.isImportSpecifier()) return;
      const { value } = p.node;
      if (BANNED_NAMES.has(value) || BANNED_STRINGS.has(value)) fail(p.node, `the string "${value}" is not allowed`);
      if (EXTERNAL_URL.test(value)) fail(p.node, "url() may only refer to an id in the scene");
    },
    TemplateElement(p) {
      if (EXTERNAL_URL.test(p.node.value.raw) && !p.node.value.raw.includes("url(#")) {
        fail(p.node, "url() may only refer to an id in the scene");
      }
    },
    JSXSpreadAttribute: (p) => fail(p.node, "spread attributes are not allowed"),
    JSXNamespacedName: (p) => fail(p.node, "namespaced names are not allowed"),
    JSXOpeningElement(p) {
      const element = p.node.name;
      if (element.type === "JSXIdentifier") {
        const { name } = element;
        if (/^[a-z]/.test(name)) {
          if (!ELEMENTS.has(name)) fail(p.node, `element <${name}> is not allowed`);
          return;
        }
        const binding = p.scope.getBinding(name);
        if (!binding) return fail(p.node, `"${name}" is not defined`);
        const component =
          binding.path.isFunctionDeclaration() ||
          binding.path.isImportSpecifier() ||
          binding.path.isImportDefaultSpecifier() ||
          (binding.path.isVariableDeclarator() && /Function/.test(binding.path.node.init?.type ?? ""));
        if (!component) fail(p.node, `<${name}> must be a component declared as a function or imported`);
        return;
      }
      if (element.type === "JSXMemberExpression") {
        const owner = element.object.name;
        const property = element.property.name;
        const source_ = imported(p.scope.getBinding(owner));
        if (source_?.from === "framer-motion" && ELEMENTS.has(property)) return;
        if (source_?.from === "react" && property === "Fragment") return;
        fail(p.node, `element <${owner}.${property}> is not allowed`);
      }
    },
    JSXAttribute(p) {
      const name = p.node.name.name;
      if (typeof name === "string" && (BANNED_ATTRIBUTES.test(name) || BANNED_NAMES.has(name))) {
        fail(p.node, `attribute "${name}" is not allowed`);
      }
    },
  });
  if (file === "Scene.jsx" && !hasDefault) problems.push({ file, line: 1, message: "Scene.jsx needs a default export" });
  return problems;
}

export function checkScene(files) {
  const problems = checkFiles(files);
  if (!problems.some((p) => /exceed/.test(p.message))) {
    for (const [file, source] of Object.entries(files)) problems.push(...checkSource(file, source, files));
  }
  return { passed: problems.length === 0, problems };
}

/** Reads a scene folder without following links out of it. */
export function readSceneDir(dir) {
  const files = {};
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isSymbolicLink()) throw new Error(`symlink in the scene folder: ${entry.name}`);
    if (entry.isFile()) files[entry.name] = fs.readFileSync(path.join(dir, entry.name), "utf8");
  }
  return files;
}

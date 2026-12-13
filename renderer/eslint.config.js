import globals from "globals";

export default [
  { ignores: ["node_modules/**", "out/**"] },
  {
    files: ["**/*.{js,mjs,jsx}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.node, ...globals.browser },
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      "no-undef": "error",
      "no-unused-vars": ["error", { varsIgnorePattern: "^(React|motion|[A-Z])", argsIgnorePattern: "^_" }],
      "no-unreachable": "error",
    },
  },
];

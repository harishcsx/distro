module.exports = {
  root: true,
  env: { browser: true, es2020: true },
  parser: "@typescript-eslint/parser",
  parserOptions: { ecmaVersion: "latest", sourceType: "module", ecmaFeatures: { jsx: true } },
  plugins: ["@typescript-eslint", "react-hooks"],
  extends: ["eslint:recommended", "plugin:@typescript-eslint/recommended", "plugin:react-hooks/recommended"],
  rules: {
    "no-restricted-syntax": [
      "error",
      { selector: "Literal[value=/(^|\\s)(bg|text|border|ring|from|to|via|fill|stroke)-(blue|indigo|sky|cyan|violet|purple)-/]", message: "Blue/purple utilities are banned by the RadioFed design system." },
    ],
  },
  ignorePatterns: ["dist", "node_modules"],
};

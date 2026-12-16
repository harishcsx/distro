/** RadioFed design tokens. The default Tailwind palette is REPLACED (not
 * extended) so blue, indigo, sky, cyan, violet and purple utilities do not exist
 * and cannot be used by accident. */
/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      white: "#FFFFFF",
      black: "#000000",
      bg: "var(--bg)",
      surface: "var(--surface)",
      "surface-2": "var(--surface-2)",
      border: "var(--border)",
      text: "var(--text)",
      muted: "var(--muted)",
      primary: { DEFAULT: "var(--primary)", hover: "var(--primary-hover)", fg: "var(--primary-fg)", soft: "var(--primary-soft)" },
      critical: { DEFAULT: "var(--critical)", soft: "var(--critical-soft)", fg: "var(--critical-fg)" },
      warning: { DEFAULT: "var(--warning)", soft: "var(--warning-soft)", ink: "var(--warning-ink)" },
      normal: { DEFAULT: "var(--normal)", soft: "var(--normal-soft)", ink: "var(--normal-ink)" },
      terracotta: "#A4502E",
      olive: "#6B7A2E",
      warmgrey: "#8A847A",
      charcoal: "#3A3733",
    },
    fontFamily: {
      sans: ["Inter", "IBM Plex Sans", "system-ui", "sans-serif"],
      mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
    },
    extend: {
      fontSize: { base: ["15px", "1.5"], finding: ["16px", "1.4"] },
      boxShadow: { card: "0 1px 2px rgba(28,27,25,0.06)" },
      transitionDuration: { DEFAULT: "120ms" },
    },
  },
  plugins: [],
};

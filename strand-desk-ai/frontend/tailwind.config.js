/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#090d16",
        panel: "#0f1524",
        panel2: "#131b2e",
        line: "#1d2740",
        muted: "#7d8aa6",
        emerald: { 400: "#34d399", 500: "#10b981" },
        amber: { 400: "#fbbf24", 500: "#f59e0b" },
        crimson: { 400: "#f87171", 500: "#e5484d" },
      },
      fontFamily: {
        mono: ["JetBrains Mono", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
    },
  },
  plugins: [],
};

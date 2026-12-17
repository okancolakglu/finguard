import type { Config } from "tailwindcss";

// Colours are CSS variables (src/design/tokens.css), so light and dark share one class set.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)",
        surface: "var(--sf)",
        surface2: "var(--sf2)",
        line: "var(--ln)",
        ink: "var(--tx)",
        muted: "var(--mu)",
        accent: "var(--acc)",
        "on-accent": "var(--on-acc)",
        side: { DEFAULT: "var(--side)", ink: "var(--side-tx)", muted: "var(--side-mu)" },
        code: { bg: "var(--code-bg)", ink: "var(--code-tx)" },
        ok: { fg: "var(--gfg)", bg: "var(--gbg)" },
        hold: { fg: "var(--afg)", bg: "var(--abg)" },
        bad: { fg: "var(--rfg)", bg: "var(--rbg)" },
        gone: { fg: "var(--xfg)", bg: "var(--xbg)" },
        frozen: { fg: "var(--bfg)", bg: "var(--bbg)" },
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "monospace"],
      },
      fontSize: {
        display: ["34px", { lineHeight: "40px", fontWeight: "600", letterSpacing: "-0.02em" }],
        title: ["22px", { lineHeight: "28px", fontWeight: "600" }],
        heading: ["15px", { lineHeight: "22px", fontWeight: "600" }],
        body: ["14px", { lineHeight: "21px" }],
        small: ["12px", { lineHeight: "18px" }],
        money: ["30px", { lineHeight: "33px", fontWeight: "500" }],
      },
      borderRadius: { nav: "8px", field: "10px", alert: "12px", card: "14px" },
      boxShadow: { card: "var(--sh)" },
      transitionDuration: { DEFAULT: "180ms" },
      transitionTimingFunction: { DEFAULT: "ease-out" },
    },
  },
  plugins: [],
} satisfies Config;

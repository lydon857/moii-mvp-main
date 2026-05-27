import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: "#060812",
          1: "#0A0E1C",
          2: "#0F1428",
        },
        blue: {
          DEFAULT: "#4D8BFF",
          light: "#7AABFF",
        },
        violet: {
          DEFAULT: "#8B5CF6",
          light: "#B794FF",
        },
        cyan: {
          DEFAULT: "#00E5FF",
        },
        gold: {
          DEFAULT: "#FFB020",
        },
        orange: {
          DEFAULT: "#FF6B35",
        },
        red: {
          DEFAULT: "#FF3B5C",
        },
      },
      fontFamily: {
        sans: [
          "HarmonyOS Sans SC",
          "Space Grotesk",
          "-apple-system",
          "PingFang SC",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      maxWidth: {
        content: "672px",
        page: "1280px",
      },
      animation: {
        "pulse-glow": "pulse-glow 3s ease-in-out infinite",
        "shimmer": "shimmer 2s ease-in-out infinite",
        "float-y": "float 6s ease-in-out infinite",
      },
      backdropFilter: {
        none: "none",
        blur: "blur(20px)",
      },
      transitionTimingFunction: {
        "smooth": "cubic-bezier(0.4, 0.0, 0.2, 1)",
      },
    },
  },
  plugins: [],
};

export default config;

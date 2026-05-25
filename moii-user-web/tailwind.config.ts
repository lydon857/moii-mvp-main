import type { Config } from "tailwindcss";

// 视觉 token 跟 index.html 的 :root 变量对齐，颜色用 hex 而非 RGB tuple
const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  // 暗色主题默认开启（不再切换主题）
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: "#060812",
          1: "#0A0E1C",
          2: "#0F1428",
        },
        // 设计 token 取 index.html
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
        content: "672px",  // max-w-2xl
        page: "1280px",    // max-w-7xl  对应 index.html 的 .max-w-7xl
      },
    },
  },
  plugins: [],
};

export default config;

import type { Config } from "tailwindcss";

// DESIGN.md §5.1 视觉风格 tokens
const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "#5B5BD6", // 紫蓝主色（DESIGN.md §5.1，待运营确认）
          hover: "#4848C2",
        },
        accent: {
          DEFAULT: "#FF6B6B", // 暖红强调（CTA）
          hover: "#E55858",
        },
        // 直接用 Tailwind 自带 gray-50/950 + slate 系列做 light/dark 文字
        success: "#10B981",
        error: "#EF4444",
      },
      fontFamily: {
        sans: [
          "Inter",
          "PingFang SC",
          "Microsoft YaHei",
          "ui-sans-serif",
          "system-ui",
          "sans-serif",
        ],
      },
      borderRadius: {
        // DESIGN.md §5.4
        xl: "12px",
        lg: "8px",
      },
      maxWidth: {
        content: "672px", // max-w-2xl
        page: "1280px",   // max-w-7xl
      },
    },
  },
  plugins: [],
};

export default config;

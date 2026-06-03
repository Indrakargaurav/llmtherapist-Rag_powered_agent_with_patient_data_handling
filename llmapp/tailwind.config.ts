import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
      },
      colors: {
        brand: {
          DEFAULT: "#7C3AED",
          light: "#8B5CF6",
          dark: "#6D28D9",
          xdark: "#4C1D95",
        },
        gold: {
          DEFAULT: "#D97706",
          light: "#F59E0B",
          pale: "#FEF3C7",
        },
        surface: {
          DEFAULT: "#F7F6FF",
          card: "#FFFFFF",
          muted: "#F1F0F9",
        },
      },
      boxShadow: {
        soft: "0 2px 15px -3px rgba(0,0,0,0.04), 0 4px 6px -4px rgba(0,0,0,0.02)",
        card: "0 1px 3px 0 rgba(0,0,0,0.06), 0 1px 2px -1px rgba(0,0,0,0.04)",
        violet: "0 4px 20px rgba(124, 58, 237, 0.25)",
        "violet-lg": "0 8px 32px rgba(124, 58, 237, 0.3)",
        luxury: "0 8px 40px rgba(124, 58, 237, 0.12), 0 2px 8px rgba(0,0,0,0.05)",
        gold: "0 4px 20px rgba(217, 119, 6, 0.2)",
      },
      backgroundImage: {
        "brand-gradient": "linear-gradient(135deg, #7C3AED 0%, #6D28D9 100%)",
        "auth-panel": "linear-gradient(145deg, #5B21B6 0%, #7C3AED 40%, #6D28D9 70%, #4C1D95 100%)",
        "header-gradient": "linear-gradient(135deg, #7C3AED 0%, #8B5CF6 50%, #6D28D9 100%)",
      },
      keyframes: {
        "fade-in-up": {
          from: { opacity: "0", transform: "translateY(10px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        "fade-in-up": "fade-in-up 0.3s cubic-bezier(0.16, 1, 0.3, 1) forwards",
      },
    },
  },
  plugins: [],
};
export default config;

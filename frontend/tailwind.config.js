/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#FFFFFF",
        surface: "#F8FAFC",
        line: "#E2E8F0",
        ink: "#0C0F14",
        "ink-soft": "#475569",
        "ink-muted": "#64748B",
        accent: "#1A5CFF",
        "accent-hover": "#154EE0",
        // Semantic aliases preserved for existing utility classes
        paper: "#F8FAFC",
        "paper-line": "#E2E8F0",
        seal: "#DC2626",
        registrar: "#0F766E",
        caution: "#B45309",
        steel: "#1A5CFF",
      },
      fontFamily: {
        display: ["'Plus Jakarta Sans'", "Inter", "sans-serif"],
        body: ["Inter", "'Plus Jakarta Sans'", "sans-serif"],
        mono: ["'JetBrains Mono'", "monospace"],
      },
      keyframes: {
        stampDrop: {
          "0%": { transform: "translateY(-20px) rotate(-12deg) scale(1.18)", opacity: "0" },
          "60%": { transform: "translateY(2px) rotate(-3deg) scale(1.02)", opacity: "1" },
          "100%": { transform: "translateY(0) rotate(-4deg) scale(1)", opacity: "1" },
        },
        hover: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-5px)" },
        },
      },
      animation: {
        stamp: "stampDrop 0.45s cubic-bezier(0.22,1,0.36,1) forwards",
        hover: "hover 2.2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

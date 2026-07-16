/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          DEFAULT: "#121218",
          elevated: "#1B1B24",
          soft: "#232330",
        },
        paper: {
          DEFAULT: "#F2EEE4",
          soft: "#F7F5EF",
          card: "#FFFFFF",
        },
        line: {
          DEFAULT: "#2A2A36",
          light: "#E4E0D4",
        },
        muted: {
          DEFAULT: "#8B8A99",
          light: "#8A8878",
        },
        gold: {
          DEFAULT: "#E8A33D",
          hover: "#F0B45C",
          soft: "rgba(232, 163, 61, 0.12)",
        },
        teal: {
          DEFAULT: "#3FBFAD",
          soft: "rgba(63, 191, 173, 0.12)",
        },
        danger: {
          DEFAULT: "#E85D5D",
          soft: "rgba(232, 93, 93, 0.12)",
        },
      },
      fontFamily: {
        display: ["Space Grotesk", "sans-serif"],
        body: ["Inter", "sans-serif"],
        mono: ["JetBrains Mono", "monospace"],
      },
      borderRadius: {
        sm: "8px",
        DEFAULT: "12px",
        lg: "16px",
        xl: "20px",
      },
      spacing: {
        18: "4.5rem",
      },
      boxShadow: {
        card: "0 1px 2px rgba(0,0,0,0.04), 0 8px 24px -8px rgba(0,0,0,0.12)",
        "card-dark": "0 1px 2px rgba(0,0,0,0.2), 0 8px 32px -8px rgba(0,0,0,0.5)",
        glow: "0 0 0 1px rgba(232,163,61,0.4), 0 0 24px rgba(232,163,61,0.18)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: 0, transform: "translateY(8px)" },
          "100%": { opacity: 1, transform: "translateY(0)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.5s cubic-bezier(0.16,1,0.3,1) both",
        shimmer: "shimmer 2s linear infinite",
      },
    },
  },
  plugins: [],
};
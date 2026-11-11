/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#111113",
        surface: "#18181b",
        elevated: "#222226",
      },
    },
  },
  plugins: [],
};

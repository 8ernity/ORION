/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#171717",
        primary: "#171717",
        sidebar: "#202020",
        rail: "#1D1D1D",
        surface: "#262626",
        inputBg: "#333333",
        hover: "#2D2D2D",
        selected: "#383838",
        active: "#404040",
        borderDefault: "#303030",
        borderSubtle: "#292929",
      },
    },
  },
  plugins: [],
};

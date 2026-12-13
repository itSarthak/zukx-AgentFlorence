// Mirrors themes/manim-style-ui/tokens/tokens.json. The theme gate checks scene colours against it.
export const C = Object.freeze({
  background: "#000000",
  white: "#FFFFFF",
  gray: "#888888",
  dim: "#444444",
  neutral: "#BBBBBB",
  blue: "#58C4DD",
  blueDark: "#1C758A",
  teal: "#5CD0B3",
  green: "#83C167",
  red: "#FC6255",
  yellow: "#FFFF00",
  gold: "#F0AC5F",
  maroon: "#C55F73",
  purple: "#9A72AC",
  pink: "#D147BD",
});

export const theme = Object.freeze({
  color: C,
  width: 1080,
  height: 1920,
  centerX: 540,
  safeX: Object.freeze([80, 1000]),
  captionY: 1475,
  essentialBottom: 1620,
  font: "KaTeX_Main, serif",
});

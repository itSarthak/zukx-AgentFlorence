// The writer is shown tokens.json, so every name in it is on `theme` too. `C` holds the short colour
// names the components use. The theme gate checks scene colours against the tokens.
import tokens from "../../themes/manim-style-ui/tokens/tokens.json" with { type: "json" };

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
  ...tokens,
  color: Object.freeze({ ...tokens.color, ...C }),
  width: 1080,
  height: 1920,
  centerX: 540,
  safeX: Object.freeze([80, 1000]),
  captionY: 1475,
  essentialBottom: 1620,
  font: "KaTeX_Main, serif",
});

import { markReady, time } from "./clock.js";

import { StrictMode, useEffect } from "react";
import { createRoot } from "react-dom/client";
import data from "virtual:data";
import SceneModule from "virtual:scene";

import { Captions } from "./Captions.jsx";
import "./fonts.css";
import { theme } from "./theme.js";

// A cue is a script word index and a lead: the picture moves slightly before the word is spoken.
const cues = Object.freeze(
  Object.fromEntries(
    Object.entries(data.cues ?? {}).flatMap(([name, cue]) => {
      const word = data.timing.words[cue.word];
      return word ? [[name, Math.max(0, word.start - (cue.lead ?? 0.15))]] : [];
    }),
  ),
);

function Stage() {
  useEffect(() => {
    const faces = ["400 54px KaTeX_Main", "italic 400 44px KaTeX_Main", "700 54px KaTeX_Main", "italic 400 54px KaTeX_Math"];
    Promise.all(faces.map((face) => document.fonts.load(face)))
      .then(() => document.fonts.ready)
      .then(markReady);
  }, []);
  return (
    <svg
      width={1080}
      height={1920}
      viewBox="0 0 1080 1920"
      style={{ display: "block", background: theme.color.background, fontFamily: theme.font, fill: theme.color.white }}
    >
      <g data-layer="scene">
        <SceneModule time={time} cues={cues} theme={theme} />
      </g>
      <g data-layer="captions">
        <Captions time={time} words={data.timing.words} />
      </g>
    </svg>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <Stage />
  </StrictMode>,
);

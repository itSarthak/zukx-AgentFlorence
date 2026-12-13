// The only contract with a theme: export `Short({ time })`, where `time` is a framer-motion MotionValue
// in seconds, and render something that is a pure function of it (no wall-clock animation).
// This placeholder draws a square that grows on the second cue. Replace it with your scenes.
import React from "react";
import { motion, useTransform } from "framer-motion";
import { Captions } from "./Captions.jsx";
import { Q, BREAKS } from "./cues.js";
import timing from "./timing.json";

const lines = BREAKS.map((from, i) => timing.words.slice(from, BREAKS[i + 1]));

export function Short({ time }) {
  const size = useTransform(time, [Q.second, Q.second + 0.5], [200, 580]);
  return (
    <svg width={1080} height={1920} viewBox="0 0 1080 1920" style={{ display: "block", background: "#000", fontFamily: "serif" }}>
      <motion.rect x={250} y={600} width={size} height={size} fill="none" stroke="#58C4DD" strokeWidth={7} />
      <Captions time={time} lines={lines} />
    </svg>
  );
}

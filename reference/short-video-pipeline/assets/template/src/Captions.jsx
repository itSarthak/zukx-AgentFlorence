// Minimal fixed-position captions: the word being spoken is highlighted. Replace freely.
// Props: time (MotionValue, seconds), lines (array of arrays of {text, start, end}).
import React from "react";
import { motion, useTransform } from "framer-motion";

function Word({ time, word, until }) {
  const fill = useTransform(time, (t) => (t >= word.start - 0.04 && t < until ? "#FFFF00" : "#FFFFFF"));
  return <motion.tspan fill={fill}>{word.text + " "}</motion.tspan>;
}

function Line({ time, words, end }) {
  const opacity = useTransform(time, (t) => (t >= words[0].start - 0.08 && t < end ? 1 : 0));
  return (
    <motion.text x={540} y={1475} textAnchor="middle" fontSize={54} style={{ opacity }}>
      {words.map((w, i) => <Word key={i} time={time} word={w} until={words[i + 1] ? words[i + 1].start - 0.04 : w.end + 0.25} />)}
    </motion.text>
  );
}

export function Captions({ time, lines }) {
  return lines.map((words, i) => <Line key={i} time={time} words={words} end={lines[i + 1] ? lines[i + 1][0].start - 0.08 : Infinity} />);
}

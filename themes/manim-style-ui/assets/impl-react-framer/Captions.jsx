// Fixed-position captions; the word being spoken turns yellow. Props:
//   time   MotionValue (seconds)
//   lines  array of lines, each an array of words: { text, start, end } (seconds)
// Show the SCRIPT's words (not a transcript), with timings aligned to them.
import React from "react";
import { motion, useTransform } from "framer-motion";
import { C } from "./anim.jsx";

function Word({ time, word, until }) {
  const fill = useTransform(time, (t) => (t >= word.start - 0.04 && t < until ? C.yellow : C.white));
  return <motion.tspan fill={fill}>{word.text + " "}</motion.tspan>;
}

function Line({ time, words, end, y }) {
  const opacity = useTransform(time, (t) => (t >= words[0].start - 0.08 && t < end ? 1 : 0));
  return (
    <motion.text x={540} y={y} textAnchor="middle" fontSize={54} style={{ opacity }}>
      {words.map((w, i) => (
        <Word key={i} time={time} word={w} until={words[i + 1] ? words[i + 1].start - 0.04 : w.end + 0.25} />
      ))}
    </motion.text>
  );
}

export function Captions({ time, lines, y = 1475 }) {
  return lines.map((words, i) => (
    <Line key={i} time={time} words={words} y={y} end={lines[i + 1] ? lines[i + 1][0].start - 0.08 : Infinity} />
  ));
}

/** Helper: split a flat word list into caption lines at the given start indexes, e.g. breaks = [0, 7, 13]. */
export const toLines = (words, breaks) => breaks.map((from, i) => words.slice(from, breaks[i + 1]));

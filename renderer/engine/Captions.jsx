// Captions belong to the engine, not the scene: fixed position, the spoken word highlighted.
import { motion, useTransform } from "framer-motion";

import { C } from "./theme.js";

const MAX_CHARS = 28;

/** Break the script into lines that fit the safe width, preferring sentence ends. */
export function captionLines(words) {
  const lines = [];
  let line = [];
  let length = 0;
  for (const word of words) {
    if (line.length && length + 1 + word.text.length > MAX_CHARS) {
      lines.push(line);
      line = [];
      length = 0;
    }
    length += (line.length ? 1 : 0) + word.text.length;
    line.push(word);
    if (/[.!?]$/.test(word.text)) {
      lines.push(line);
      line = [];
      length = 0;
    }
  }
  if (line.length) lines.push(line);
  return lines;
}

function Word({ time, word, until, last }) {
  const fill = useTransform(time, (t) => (t >= word.start - 0.04 && t < until ? C.yellow : C.white));
  return <motion.tspan fill={fill}>{word.text + (last ? "" : " ")}</motion.tspan>;
}

function Line({ time, words, end }) {
  const opacity = useTransform(time, (t) => (t >= words[0].start - 0.08 && t < end ? 1 : 0));
  return (
    <motion.text data-caption="true" x={540} y={1475} textAnchor="middle" fontSize={54} style={{ opacity }}>
      {words.map((w, i) => (
        <Word
          key={i}
          time={time}
          word={w}
          last={i === words.length - 1}
          until={words[i + 1] ? words[i + 1].start - 0.04 : w.end + 0.25}
        />
      ))}
    </motion.text>
  );
}

export function Captions({ time, words }) {
  const lines = captionLines(words);
  return lines.map((line, i) => (
    <Line key={i} time={time} words={line} end={lines[i + 1] ? lines[i + 1][0].start - 0.08 : Infinity} />
  ));
}

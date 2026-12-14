// The theme's components. Every one is a pure function of `time`, a motion value in seconds, so any
// frame can be produced by seeking. Nothing here may use wall-clock animation.
import { isMotionValue, motion, useTransform } from "framer-motion";

import { time as clock } from "./clock.js";
import { C } from "./theme.js";

export { C };

const clamp = (v) => Math.min(1, Math.max(0, v));
export const smooth = (t) => t * t * t * (10 + t * (-15 + 6 * t));

// There is only one clock. A component handed anything else as `time`, such as a start time,
// follows the clock anyway rather than taking the whole scene down.
const running = (time) => (isMotionValue(time) ? time : clock);

/** 0 to 1 progress starting at `start` seconds, lasting `dur`. */
export function useP(time, start, dur = 0.7, ease = smooth) {
  return useTransform(running(time), (t) => ease(clamp((t - start) / dur)));
}

/** Interpolate through keyframes [[time, value], ...]. */
export function useKeys(time, keys) {
  return useTransform(running(time), (t) => {
    if (t <= keys[0][0]) return keys[0][1];
    for (let i = 1; i < keys.length; i++) {
      const [t1, v1] = keys[i];
      const [t0, v0] = keys[i - 1];
      if (t <= t1) return v0 + (v1 - v0) * smooth(clamp((t - t0) / (t1 - t0)));
    }
    return keys[keys.length - 1][1];
  });
}

/** Fades and rises its children in at `from`, out at `to`. */
export function Show({ time, from = 0, to = 999, rise = 24, fade = 0.35, children }) {
  const opacity = useTransform(
    running(time),
    (t) => smooth(clamp((t - from) / fade)) * (1 - smooth(clamp((t - to) / 0.25))),
  );
  const y = useTransform(running(time), (t) => (1 - smooth(clamp((t - from) / fade))) * rise);
  return <motion.g style={{ opacity, y }}>{children}</motion.g>;
}

function Glyph({ time, at, char, color }) {
  const p = useP(time, at, 0.28);
  const strokeOpacity = useTransform(p, [0, 0.3, 1], [0, 1, 0]);
  const fillOpacity = useTransform(p, [0.25, 1], [0, 1]);
  return (
    <motion.tspan fill={color} stroke={color} strokeWidth={1.5} style={{ fillOpacity, strokeOpacity }}>
      {char}
    </motion.tspan>
  );
}

/** Each glyph is outlined, then filled, left to right. */
export function Write({ time, at, dur = 0.7, text, x = 540, y, size = 80, color = C.white, italic = false, to = 999 }) {
  const opacity = useTransform(running(time), (t) => 1 - smooth(clamp((t - to) / 0.2)));
  const chars = [...String(text)];
  return (
    <motion.text
      x={x}
      y={y}
      textAnchor="middle"
      fontSize={size}
      fontStyle={italic ? "italic" : "normal"}
      style={{ opacity, whiteSpace: "pre" }}
      xmlSpace="preserve"
    >
      {chars.map((c, i) => (
        <Glyph key={i} time={time} at={at + (i / chars.length) * dur} char={c} color={color} />
      ))}
    </motion.text>
  );
}

export function T({ x = 540, y, size = 44, color = C.white, anchor = "middle", italic, weight, children }) {
  return (
    <text x={x} y={y} fontSize={size} fill={color} textAnchor={anchor} fontStyle={italic ? "italic" : undefined} fontWeight={weight}>
      {children}
    </text>
  );
}

/** A path that draws itself on. */
export function Draw({ time, at = 0, dur = 0.7, d, color = C.white, width = 5, fill = "none" }) {
  const pathLength = useP(time, at, dur);
  const opacity = useTransform(running(time), (t) => (t > at ? 1 : 0));
  return <motion.path d={d} stroke={color} strokeWidth={width} fill={fill} strokeLinecap="round" style={{ pathLength, opacity }} />;
}

/** A whole beat: quick fade in at `from`, quick fade out at `to`. */
export function Scene({ time, from = 0, to = 999, children }) {
  const opacity = useTransform(
    running(time),
    (t) => smooth(clamp((t - from) / 0.18)) * (1 - smooth(clamp((t - to + 0.12) / 0.18))),
  );
  const display = useTransform(opacity, (o) => (o < 0.001 ? "none" : "inline"));
  return <motion.g style={{ opacity, display }}>{children}</motion.g>;
}

/** Scale-and-fade pop for one element. */
export function Pop({ time, at = 0, dur = 0.25, children }) {
  const p = useP(time, at, dur);
  return <motion.g style={{ opacity: p, scale: p }}>{children}</motion.g>;
}

export function Title({ time, at = 0, name, tag, color = C.white, size = 100 }) {
  return (
    <g>
      <Write time={time} at={at} dur={0.28} text={name} y={330} size={size} color={color} />
      <Show time={time} from={at + 0.12} fade={0.25}>
        <T y={410} size={44} color={C.gray} italic>{tag}</T>
      </Show>
    </g>
  );
}

export function Readout({ time, at = 0, big, color = C.white, small, note }) {
  return (
    <Show time={time} from={at} fade={0.25}>
      <T y={1235} size={80} color={color}>{big}</T>
      <T y={1305} size={46}>{small}</T>
      {note ? <T y={1362} size={37} color={C.gray} italic>{note}</T> : null}
    </Show>
  );
}

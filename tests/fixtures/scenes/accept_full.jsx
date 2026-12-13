import React, { useMemo } from "react";
import { motion, useTransform } from "framer-motion";
import { C, T, Show, Draw, useKeys } from "@engine/components";
import { theme } from "@engine/theme";

function Bar({ time, index, height }) {
  const grow = useTransform(time, [0, 1], [0, height]);
  return <motion.rect x={200 + index * 60} y={600} width={40} height={grow} fill={C.blue} />;
}

export default function Scene({ time, cues }) {
  const bars = useMemo(() => Array.from({ length: 4 }, (_, i) => 100 + i * 40), []);
  const y = useKeys(time, [[0, 0], [1, 20]]);
  const labels = ["a", "b"];
  return (
    <motion.g style={{ y }}>
      {bars.map((h, i) => (
        <Bar key={i} time={time} index={i} height={h} />
      ))}
      <Show time={time} from={cues.grow ?? 0}>
        <T y={330} size={theme.width > 0 ? 64 : 48}>{labels[0]}</T>
      </Show>
      <Draw time={time} d={`M ${Math.round(theme.centerX)} 500 h 100`} color={C.teal} />
      <defs>
        <clipPath id="c">
          <circle cx={540} cy={700} r={100} />
        </clipPath>
      </defs>
      <circle clipPath="url(#c)" cx={540} cy={700} r={90} fill={C.green} />
      <React.Fragment />
      <>{null}</>
    </motion.g>
  );
}

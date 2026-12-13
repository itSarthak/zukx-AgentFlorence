// The fixed trusted scene used before any model writes one.
import { motion, useTransform } from "framer-motion";
import { C, Draw, Pop, T, Write } from "@engine/components";

export default function Scene({ time }) {
  const size = useTransform(time, [0.2, 1], [120, 460]);
  return (
    <g>
      <Write time={time} at={0.05} dur={0.4} text="One idea" y={330} size={100} color={C.yellow} />
      <Draw time={time} at={0.1} dur={0.5} d="M 280 560 h 520 v 520 h -520 Z" color={C.blue} width={7} />
      <motion.rect x={310} y={590} width={size} height={size} fill={C.teal} fillOpacity={0.22} />
      <Pop time={time} at={0.6}>
        <T y={1235} size={80} color={C.teal}>in one picture</T>
      </Pop>
    </g>
  );
}

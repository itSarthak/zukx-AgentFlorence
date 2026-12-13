import { motion } from "framer-motion";
export default function Scene({ time, cues, theme }) {
  return <motion.g whileInView={{ x: 1 }} />;
}

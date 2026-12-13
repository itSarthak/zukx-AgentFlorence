// Imported before any scene module, so the export hooks exist and are locked before scene code runs.
import { motionValue } from "framer-motion";

export const time = motionValue(0);
let ready = false;
export const markReady = () => {
  ready = true;
};

const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));

const seek = async (seconds) => {
  time.set(seconds);
  await nextFrame();
  await nextFrame();
};

Object.defineProperty(window, "__seek", { value: seek, writable: false, configurable: false });
Object.defineProperty(window, "__ready", { get: () => ready, configurable: false });

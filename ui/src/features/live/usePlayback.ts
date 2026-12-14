import { useEffect, useState } from "react";

const TICK_MS = 800;

/** Steps a cursor through a recorded feed. A null cursor means "show it as it is now". */
export function usePlayback(length: number) {
  const [cursor, setCursor] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  useEffect(() => {
    if (!playing || cursor === null) return;
    if (cursor >= length) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => setCursor(cursor + 1), TICK_MS / speed);
    return () => clearTimeout(timer);
  }, [playing, cursor, length, speed]);

  return {
    cursor,
    playing,
    speed,
    setSpeed,
    play: (from: number) => {
      setCursor(from);
      setPlaying(true);
    },
    seek: (to: number) => {
      setCursor(Math.max(0, Math.min(length, to)));
      setPlaying(false);
    },
    toggle: () => {
      if (!playing && cursor !== null && cursor >= length) setCursor(0);
      setPlaying(!playing);
    },
    live: () => {
      setCursor(null);
      setPlaying(false);
    },
  };
}

export type Playback = ReturnType<typeof usePlayback>;

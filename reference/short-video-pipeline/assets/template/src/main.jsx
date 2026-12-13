import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { motionValue } from "framer-motion";
import { FONTS } from "./fonts.js";
import { Short } from "./Short.jsx";
import timing from "./timing.json";

// The single clock. Every animation in the video is a function of this value.
const time = motionValue(0);
const rendering = new URLSearchParams(location.search).has("render");

const nextFrame = () => new Promise((r) => requestAnimationFrame(r));
window.__seek = async (t) => {
  time.set(t);
  await nextFrame();
  await nextFrame();
};

function Player() {
  const audio = useRef(null);
  const [playing, setPlaying] = useState(false);
  const [scale, setScale] = useState(1);

  useEffect(() => {
    const fit = () => setScale(rendering ? 1 : Math.min(innerWidth / 1080, innerHeight / 1920));
    fit();
    addEventListener("resize", fit);
    Promise.all(FONTS.map((f) => document.fonts.load(f)))
      .then(() => document.fonts.ready)
      .then(() => (window.__ready = true));
    return () => removeEventListener("resize", fit);
  }, []);

  useEffect(() => {
    if (!playing) return;
    let id;
    const tick = () => {
      time.set(audio.current.currentTime);
      id = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(id);
  }, [playing]);

  const toggle = () => (audio.current.paused ? audio.current.play() : audio.current.pause());

  return (
    <div
      onClick={rendering ? undefined : toggle}
      style={{ width: 1080 * scale, height: 1920 * scale, margin: rendering ? 0 : "0 auto", cursor: "pointer", position: "relative" }}
    >
      <div style={{ width: 1080, height: 1920, transform: `scale(${scale})`, transformOrigin: "0 0" }}>
        <Short time={time} />
      </div>
      {!rendering && (
        <>
          <audio
            ref={audio}
            src="/audio/voice.wav"
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onEnded={() => time.set(timing.duration)}
          />
          {!playing && (
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", color: "#fff", fontSize: 72 * scale + 16 }}>
              ▶
            </div>
          )}
        </>
      )}
    </div>
  );
}

document.body.style.cssText = "margin:0;background:#000;overflow:hidden";
createRoot(document.getElementById("root")).render(<Player />);

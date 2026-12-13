# React + Framer Motion reference implementation

Optional. The theme works in any stack; this is one working implementation of `../../references/components.md`.

Files: `anim.jsx` (palette, `smooth`, `useP`, `useKeys`, `Show`, `Write`, `Draw`, `Scene`, `Pop`, `Title`, `Readout`, `T`) and `Captions.jsx`.

Minimal use:

```jsx
import { motionValue } from "framer-motion";
import { C, Write, Draw, Scene, Title, Readout } from "./anim.jsx";

export const time = motionValue(0);            // seconds; you move it

export function Short({ time }) {
  return (
    <svg width={1080} height={1920} viewBox="0 0 1080 1920" style={{ background: "#000", fontFamily: "KaTeX_Main, serif" }}>
      <Scene time={time} from={0} to={3}>
        <Write time={time} at={0.1} dur={0.6} text="One idea?" y={330} size={100} color={C.yellow} />
        <Draw time={time} at={0.3} dur={0.6} d="M 250 530 h 580 v 580 h -580 Z" color={C.blue} width={7} />
      </Scene>
      <Scene time={time} from={3}>
        <Title time={time} at={3} name="The answer" tag="in one line" color={C.teal} />
        <Readout time={time} at={3.4} color={C.teal} big="0.1 unit" small="one fact" note="a small caveat" />
      </Scene>
    </svg>
  );
}
```

Writing your own components: one component per animated item (hooks cannot run in loops); for a MotionValue-driven SVG attribute use `attrX` / `attrY` on `motion.*` elements (plain `x`/`y` become transforms); use plain `x`/`y` for static numbers; pass a MotionValue as the child of `motion.text` to show a changing number. Never use `animate`, `transition`, `whileInView` or `layout` props: they run on the wall clock.

Fonts: `npm i katex`, then `import "katex/dist/katex.min.css"` (provides KaTeX_Main and KaTeX_Math), and wait for `document.fonts.load("400 40px KaTeX_Main")` (and the italic) before capturing any frame.

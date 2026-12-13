# Contract: renderer service and scene code

## What a scene writer submits

- `Scene.jsx` and up to 5 helper `.jsx` files in the scene folder, 200 KB in total.
- `cues.json`: named cues, each a script word index and a lead time. Data, not code.
- `export default function Scene({ time, cues, theme })`, where `time` is the single motion value in
  seconds. The frame must depend only on these arguments. Captions belong to the fixed engine.

### Allowed

Imports from `react` (element creation, `useMemo`), `framer-motion` (`motion`, `useTransform`),
`@engine/components`, `@engine/theme` and sibling scene files. Ordinary JavaScript for geometry and
motion, and SVG and HTML drawing elements.

### Rejected before compiling

Any other import; dynamic `import()`; path escapes and symlinks; `window`, `document`, `globalThis`,
`self`, `Function`, `eval`, `Date`, `performance`, `Math.random`, timers, `requestAnimationFrame`,
network APIs; `constructor`, `prototype`, `__proto__`; effects, state and refs; event handlers,
`dangerouslySetInnerHTML`, `href` and `src`; `script`, `iframe`, `image`, `canvas`,
`foreignObject`; `animate`, `transition`, `while*`, `AnimatePresence`, `layoutId`, CSS animation.

The allow-list is applied twice: on the parsed syntax tree, and again when the bundler resolves each
import.

## Endpoints (reachable only by the worker)

| Call | Body and result |
|---|---|
| `PUT /blobs/{sha256}` | Upload one input; the hash and size are verified |
| `POST /jobs` | Manifest: `kind` (`check`, `stills`, `video`), scene, asset, audio and timing hashes, cues, viewport, fps, frames, allowed numbers from the plan |
| `GET /jobs/{id}` | `status`, artifact hashes, gate report, errors with file, line or frame, timings, engine digest |
| `GET /blobs/{sha256}` | Fetch an output; the worker verifies the hash |

Cache key = manifest hash + engine, theme, gate-policy and runtime digests. One job runs at a time,
with a kill deadline. No shared volume.

## Isolation

Non-root, read-only root filesystem, tmpfs scratch, CPU, memory and pid limits, no secrets, no host
mounts, no Docker socket, a network containing only the worker. Each job uses a fresh directory and
browser. The page is served from memory with a Content-Security-Policy of `default-src 'none'` and
`script-src` limited to the built bundle (no `eval`); the browser blocks every other request and
resolves no host names.

## Gate authority

Scene code runs in the page, so the page is not trusted to judge it:

- Measurements come from the browser's debugging protocol outside the page's JavaScript.
- The service chooses the frames; the engine's clock hooks cannot be reassigned.
- The verdict is produced by the service and bound to the input and output hashes.
- A missing or failed measurement fails the gate.

This reduces, but cannot prove away, the chance that hostile scene code fakes a pass. The container
limits what such code can reach.

## Gates

| Gate | How |
|---|---|
| `imports` | Syntax tree and resolver allow-list |
| `theme` | `lint-theme.mjs --strict-timeline`; errors fail |
| `determinism` | Sample frames rendered twice in different order must be identical |
| `network` | Any attempted request fails the job |
| `layout` | Every frame: no text outside x 80-1000, no text overlapping text, no visible text or essential element below y 1620 |
| `cues` | Indexes exist and are in spoken order |
| `numbers` | Every number visible on screen is in the approved plan |
| `narration`, `transcript` | Run when audio is made (see providers.md) |
| `video` | H.264, AAC, yuv420p, BT.709 limited range, 1080x1920, 30 fps, duration within 0.15 s of audio, -14 ±1.5 LUFS, peak below -1 dB |

Every gate has a passing and a failing fixture.

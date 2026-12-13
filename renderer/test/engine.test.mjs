import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { after, before, test } from "node:test";

import { buildScene, exportVideo, openStage } from "../render.mjs";
import { probe, timing, tmp, tone } from "./helpers.mjs";

const DURATION = 1.2;
let stage;

before(async () => {
  const bundle = await buildScene({ fixture: true, timing: timing(DURATION) });
  stage = await openStage(bundle);
});
after(() => stage?.close());

const pngSize = (png) => [Buffer.from(png).readUInt32BE(16), Buffer.from(png).readUInt32BE(20)];

test("frames are 1080x1920 and a function of one seekable time value", async () => {
  await stage.seek(0.9);
  const late = await stage.screenshot();
  await stage.seek(0.1);
  const early = await stage.screenshot();
  await stage.seek(0.9);
  const again = await stage.screenshot();
  assert.deepEqual(pngSize(late), [1080, 1920]);
  assert.ok(!Buffer.from(late).equals(Buffer.from(early)), "the picture must change with time");
  assert.ok(Buffer.from(late).equals(Buffer.from(again)), "the same time must give the same frame");
  assert.deepEqual(stage.errors, []);
  assert.deepEqual(stage.blocked, []);
});

test("the MP4 is H.264 and AAC, yuv420p, limited-range BT.709 at 30 fps", async () => {
  const dir = tmp();
  const out = path.join(dir, "out.mp4");
  await exportVideo(stage, { audio: tone(path.join(dir, "a.wav"), DURATION), duration: DURATION, out });
  const info = probe(out);
  const video = info.streams.find((s) => s.codec_type === "video");
  const audio = info.streams.find((s) => s.codec_type === "audio");
  assert.equal(video.codec_name, "h264");
  assert.equal(audio.codec_name, "aac");
  assert.equal(video.pix_fmt, "yuv420p");
  assert.equal(video.color_range, "tv");
  assert.equal(video.color_space, "bt709");
  assert.equal(video.color_primaries, "bt709");
  assert.equal(video.color_transfer, "bt709");
  assert.deepEqual([video.width, video.height, video.r_frame_rate], [1080, 1920, "30/1"]);
  assert.ok(Math.abs(Number(info.format.duration) - DURATION) <= 0.15);
  fs.rmSync(dir, { recursive: true });
});

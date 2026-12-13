// The renderer service: reachable only by the worker (contracts/renderer.md).
import { randomUUID } from "node:crypto";
import http from "node:http";

import { Blobs, isDigest, sha256 } from "./blobs.mjs";
import { engineDigest, runJob, validate } from "./jobs.mjs";

const MAX_BLOB = 64 * 1024 * 1024;

export function createServer({ blobs = new Blobs(), run = runJob } = {}) {
  const digest = engineDigest();
  const jobs = new Map();
  const cache = new Map();
  let queue = Promise.resolve();

  const reply = (response, status, body) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };

  const read = async (request, limit) => {
    const chunks = [];
    let size = 0;
    for await (const chunk of request) {
      size += chunk.length;
      if (size > limit) throw new Error("body too large");
      chunks.push(chunk);
    }
    return Buffer.concat(chunks);
  };

  function submit(manifest) {
    validate(manifest);
    const key = sha256(JSON.stringify(manifest) + digest);
    const id = randomUUID();
    const job = { id, status: "queued", engine_digest: digest };
    jobs.set(id, job);
    // One job at a time, so renders neither compete for memory nor distort each other's timings.
    queue = queue.then(async () => {
      job.status = "running";
      try {
        const result = cache.get(key) ?? (await run(manifest, blobs, digest));
        cache.set(key, result);
        Object.assign(job, result, { status: "done" });
      } catch (error) {
        Object.assign(job, { status: "failed", errors: [String(error.message ?? error).slice(0, 2000)] });
      }
    });
    return { id };
  }

  return http.createServer(async (request, response) => {
    try {
      const [, first, second] = new URL(request.url, "http://renderer").pathname.split("/");
      if (request.method === "GET" && first === "health") return reply(response, 200, { status: "ok" });
      if (request.method === "PUT" && first === "blobs" && isDigest(second)) {
        const data = await read(request, MAX_BLOB);
        if (sha256(data) !== second) return reply(response, 422, { error: "hash mismatch" });
        blobs.put(data);
        return reply(response, 200, { size: data.length });
      }
      if (request.method === "GET" && first === "blobs" && blobs.has(second)) {
        response.writeHead(200, { "Content-Type": "application/octet-stream" });
        return response.end(blobs.get(second));
      }
      if (request.method === "POST" && first === "jobs") {
        return reply(response, 200, submit(JSON.parse(await read(request, 1024 * 1024))));
      }
      if (request.method === "GET" && first === "jobs" && jobs.has(second)) {
        return reply(response, 200, jobs.get(second));
      }
      return reply(response, 404, { error: "not found" });
    } catch (error) {
      return reply(response, 400, { error: String(error.message ?? error).slice(0, 500) });
    }
  });
}

if (import.meta.main ?? process.argv[1]?.endsWith("server.mjs")) {
  const port = Number(process.env.PORT ?? 8100);
  createServer().listen(port, process.env.HOST ?? "127.0.0.1", () => console.log(`renderer on ${port}`));
}

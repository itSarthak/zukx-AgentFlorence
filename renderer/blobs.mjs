// Content-addressed scratch files. There is no shared volume: bytes cross the API and are verified.
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const sha256 = (data) => createHash("sha256").update(data).digest("hex");
export const isDigest = (value) => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);

export class Blobs {
  constructor(root = fs.mkdtempSync(path.join(os.tmpdir(), "af-blobs-"))) {
    this.root = root;
  }

  path(digest) {
    if (!isDigest(digest)) throw new Error("not a sha-256 digest");
    return path.join(this.root, digest);
  }

  put(data) {
    const digest = sha256(data);
    fs.writeFileSync(this.path(digest), data);
    return digest;
  }

  get(digest) {
    const file = this.path(digest);
    if (!fs.existsSync(file)) throw new Error(`blob ${digest.slice(0, 12)} was not uploaded`);
    const data = fs.readFileSync(file);
    if (sha256(data) !== digest) throw new Error(`blob ${digest.slice(0, 12)} is corrupt`);
    return data;
  }

  has(digest) {
    return isDigest(digest) && fs.existsSync(path.join(this.root, digest));
  }
}

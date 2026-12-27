#!/usr/bin/env node
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { ROOT, OLD_REL, NEW_REL, runOracle } from "./oracle.mjs";

const idx = process.argv.indexOf("--impl");
const impl = idx >= 0 ? process.argv[idx + 1] : "old";
let target = path.join(ROOT, impl === "old" ? OLD_REL : NEW_REL);
let fallback = false;
if (impl === "new" && !fs.existsSync(target)) {
  target = path.join(ROOT, OLD_REL);
  fallback = true;
}
const check = await runOracle(target);
const checksum = crypto.createHash("sha256").update(JSON.stringify(check.exports)).digest("hex").slice(0, 12);
const samples = [];
for (let i = 0; i < 5; i++) {
  const t0 = performance.now();
  await runOracle(target, { skipSyntaxCheck: true });
  samples.push(performance.now() - t0);
}
samples.sort((a, b) => a - b);
console.log(JSON.stringify({ p50_ms: Number(samples[Math.floor(samples.length / 2)].toFixed(4)), checksum, fallback_to_old: fallback, mode: check.mode }));

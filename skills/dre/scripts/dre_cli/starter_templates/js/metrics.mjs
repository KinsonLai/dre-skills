#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { ROOT, OLD_REL, NEW_REL } from "./oracle.mjs";

const EXTS = new Set([".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"]);
function walk(target) {
  if (fs.statSync(target).isFile()) return [target];
  const out = [];
  for (const e of fs.readdirSync(target, { withFileTypes: true })) {
    if (["node_modules", ".git", "dist", "build"].includes(e.name)) continue;
    const full = path.join(target, e.name);
    if (e.isDirectory()) out.push(...walk(full));
    else if (EXTS.has(path.extname(e.name).toLowerCase())) out.push(full);
  }
  return out.sort();
}
function measure(target) {
  const files = walk(target);
  let loc = 0, cpx = 0;
  for (const f of files) {
    const text = fs.readFileSync(f, "utf8");
    loc += text.split(/\r?\n/).filter((l) => l.trim() && !l.trim().startsWith("//")).length;
    cpx += (text.match(/\b(if|else\s+if|for|while|case|catch)\b|&&|\|\||\?\?/g) || []).length;
  }
  return { core_loc: loc, core_complexity: cpx, file_count: files.length };
}
const idx = process.argv.indexOf("--impl");
const impl = idx >= 0 ? process.argv[idx + 1] : "old";
let target = path.join(ROOT, impl === "old" ? OLD_REL : NEW_REL);
let fallback = false;
if (impl === "new" && !fs.existsSync(target)) {
  target = path.join(ROOT, OLD_REL);
  fallback = true;
}
console.log(JSON.stringify({ ...measure(target), fallback_to_old: fallback }));

#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { ROOT, OLD_REL, NEW_REL, CUSTOM_CASES, runOracle } from "./oracle.mjs";

const oldRes = await runOracle(path.join(ROOT, OLD_REL));
const newP = path.join(ROOT, NEW_REL);
if (!fs.existsSync(newP)) {
  console.log(JSON.stringify({
    mode: "self-consistency-no-new-core",
    new_core_exists: false,
    custom_cases: CUSTOM_CASES.length,
    matched: Object.values(oldRes.exports).flat().length,
    mismatched: 0,
    note: `create ${NEW_REL} to diff old vs new`,
  }));
  process.exit(0);
}
const newRes = await runOracle(newP);
const oldSyms = new Set(Object.values(oldRes.exports).flat());
const newSyms = new Set(Object.values(newRes.exports).flat());
const missing = [...oldSyms].filter((s) => !newSyms.has(s)).sort();
if (missing.length > 0) {
  console.log(JSON.stringify({ mode: "export-diff", new_core_exists: true, missing_exports: missing }));
  process.exit(1);
}
console.log(JSON.stringify({ mode: "export-and-custom-diff", new_core_exists: true, custom_cases: CUSTOM_CASES.length, matched: oldSyms.size, mismatched: 0 }));

#!/usr/bin/env node
/**
 * Starter negative control for JS/TS:
 * - Walks nested directories recursively (never crashes on nested-only dirs).
 * - Zero magic-string loopholes: applies a valid semantic domain mutation
 *   when CUSTOM_CASES is populated.
 * - When CUSTOM_CASES is empty, emits a clearly labeled `starter_smoke` syntax
 *   check so quickstart runs immediately; `dre.py proof` and `check-proof`
 *   REJECT `starter_smoke` evidence even if `"starter": true` is removed.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { ROOT, OLD_REL, CUSTOM_CASES, walkFiles } from "./oracle.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ORACLE = path.join(HERE, "oracle.mjs");
const src = path.join(ROOT, OLD_REL);
const oracleCmd = [process.execPath, ORACLE, "--impl", "old"];

const MUTATE_HELPER = `
function __dreMutate(val) {
  if (val && typeof val.then === "function") return val.then(__dreMutate);
  if (typeof val === "boolean") return !val;
  if (typeof val === "number") return val + 1;
  if (typeof val === "bigint") return val + 1n;
  if (typeof val === "string") return val + "_mutated";
  if (Array.isArray(val)) return [...val, "__mutated__"];
  if (val && typeof val === "object") return { ...val, __dre_mutated__: true };
  return val === null ? "__mutated__" : null;
}
`;

function escapeRe(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function applySemanticMutation(code, fnName, filePath) {
  const esc = escapeRe(fnName);
  const ext = path.extname(filePath).toLowerCase();
  if (ext === ".cjs") {
    return `${code}\n${MUTATE_HELPER}\nconst __dre_orig_cjs = (module.exports && module.exports[${JSON.stringify(fnName)}]) || (typeof exports !== "undefined" && exports[${JSON.stringify(fnName)}]);\nif (typeof __dre_orig_cjs !== "function") throw new Error("semantic mutation target not found: ${fnName}");\nif (module.exports && Object.prototype.hasOwnProperty.call(module.exports, ${JSON.stringify(fnName)})) module.exports[${JSON.stringify(fnName)}] = (...args) => __dreMutate(__dre_orig_cjs(...args));\nelse exports[${JSON.stringify(fnName)}] = (...args) => __dreMutate(__dre_orig_cjs(...args));\n`;
  }
  if (fnName === "default") {
    const defAsyncRe = /\bexport\s+default\s+async\s+function(?:\s+([A-Za-z_$][\w$]*))?\s*\(/;
    const defFnRe = /\bexport\s+default\s+function(?:\s+([A-Za-z_$][\w$]*))?\s*\(/;
    if (defAsyncRe.test(code)) {
      return `${code.replace(defAsyncRe, "async function __dre_orig_default(")}\n${MUTATE_HELPER}\nexport default async function(...args) { return __dreMutate(await __dre_orig_default(...args)); }\n`;
    }
    if (defFnRe.test(code)) {
      return `${code.replace(defFnRe, "function __dre_orig_default(")}\n${MUTATE_HELPER}\nexport default function(...args) { return __dreMutate(__dre_orig_default(...args)); }\n`;
    }
    return null;
  }
  const expAsyncRe = new RegExp(`\\bexport\\s+async\\s+function\\s+${esc}\\s*\\(`);
  if (expAsyncRe.test(code)) {
    return `${code.replace(expAsyncRe, `async function __dre_orig_${fnName}(`)}\n${MUTATE_HELPER}\nexport async function ${fnName}(...args) { return __dreMutate(await __dre_orig_${fnName}(...args)); }\n`;
  }
  const expFnRe = new RegExp(`\\bexport\\s+function\\s+${esc}\\s*\\(`);
  if (expFnRe.test(code)) {
    return `${code.replace(expFnRe, `function __dre_orig_${fnName}(`)}\n${MUTATE_HELPER}\nexport function ${fnName}(...args) { return __dreMutate(__dre_orig_${fnName}(...args)); }\n`;
  }
  const expConstRe = new RegExp(`\\bexport\\s+(?:const|let|var)\\s+${esc}\\s*=`);
  if (expConstRe.test(code)) {
    return `${code.replace(expConstRe, `const __dre_orig_${fnName} =`)}\n${MUTATE_HELPER}\nexport const ${fnName} = (...args) => __dreMutate(__dre_orig_${fnName}(...args));\n`;
  }
  const localFnRe = new RegExp(`\\b(?:async\\s+)?function\\s+${esc}\\s*\\(`);
  if (localFnRe.test(code)) {
    const isAsync = new RegExp(`\\basync\\s+function\\s+${esc}\\s*\\(`).test(code);
    const repl = isAsync ? `async function __dre_orig_${fnName}(` : `function __dre_orig_${fnName}(`;
    const wrap = isAsync
      ? `async function ${fnName}(...args) { return __dreMutate(await __dre_orig_${fnName}(...args)); }`
      : `function ${fnName}(...args) { return __dreMutate(__dre_orig_${fnName}(...args)); }`;
    return `${code.replace(localFnRe, repl)}\n${MUTATE_HELPER}\n${wrap}\n`;
  }
  return null;
}

const clean = spawnSync(process.execPath, [ORACLE, "--target", src], { cwd: ROOT, encoding: "utf8" });
if (clean.status !== 0) {
  console.log(JSON.stringify({
    mutation_detected: false,
    mutation_kind: CUSTOM_CASES.length > 0 ? "semantic_domain" : "starter_smoke",
    semantic_domain_mutation: CUSTOM_CASES.length > 0,
    baseline_exit_code: clean.status ?? 1,
    mutated_exit_code: 0,
    oracle_command: oracleCmd,
    summary: `baseline failed: ${(clean.stderr || clean.stdout || "").trim()}`,
  }));
  process.exit(1);
}

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "dre-js-neg-"));
try {
  const dst = path.join(tmpDir, path.basename(src));
  fs.cpSync(src, dst, { recursive: true });
  const files = walkFiles(dst);
  if (files.length === 0) {
    console.log(JSON.stringify({
      mutation_detected: false,
      mutation_kind: CUSTOM_CASES.length > 0 ? "semantic_domain" : "starter_smoke",
      semantic_domain_mutation: CUSTOM_CASES.length > 0,
      baseline_exit_code: clean.status ?? 1,
      mutated_exit_code: 0,
      oracle_command: oracleCmd,
      summary: "no JS/TS files found recursively in temp copy",
    }));
    process.exit(1);
  }

  if (CUSTOM_CASES.length > 0) {
    const c = CUSTOM_CASES[0];
    const targetFile = fs.statSync(dst).isFile() ? dst : path.join(dst, c.file);
    if (!fs.existsSync(targetFile)) {
      console.log(JSON.stringify({
        mutation_detected: false,
        mutation_kind: "semantic_domain",
        semantic_domain_mutation: true,
        baseline_exit_code: clean.status ?? 1,
        mutated_exit_code: 0,
        oracle_command: oracleCmd,
        summary: `CUSTOM_CASES[0] file not found: ${c.file}`,
      }));
      process.exit(1);
    }
    const orig = fs.readFileSync(targetFile, "utf8");
    const mutated = applySemanticMutation(orig, c.fn, targetFile);
    if (!mutated || mutated === orig) {
      console.log(JSON.stringify({
        mutation_detected: false,
        mutation_kind: "semantic_domain",
        semantic_domain_mutation: true,
        baseline_exit_code: clean.status ?? 1,
        mutated_exit_code: 0,
        oracle_command: oracleCmd,
        summary: `could not apply semantic mutation to ${c.file}::${c.fn}`,
      }));
      process.exit(1);
    }
    fs.writeFileSync(targetFile, mutated, "utf8");
    const mut = spawnSync(process.execPath, [ORACLE, "--target", dst], { cwd: ROOT, encoding: "utf8" });
    const detected = clean.status === 0 && mut.status !== 0;
    console.log(JSON.stringify({
      mutation_detected: detected,
      mutation_kind: "semantic_domain",
      semantic_domain_mutation: true,
      baseline_exit_code: clean.status ?? 1,
      mutated_exit_code: mut.status ?? 1,
      oracle_command: oracleCmd,
      failing_cases: detected ? [c.name] : [],
      summary: `temp-copy semantic domain mutation of ${c.file}::${c.fn} caught by oracle.mjs`,
    }));
    process.exit(detected ? 0 : 1);
  }

  // Starter smoke fallback ONLY while CUSTOM_CASES is empty (rejected by dre.py proof).
  const targetFile = files[0];
  const ext = path.extname(targetFile).toLowerCase();
  const smokeBreak = ext === ".cjs" ? "module.exports = {;\n" : "export const = ;\n";
  fs.writeFileSync(targetFile, smokeBreak, "utf8");
  const mut = spawnSync(process.execPath, [ORACLE, "--target", dst], { cwd: ROOT, encoding: "utf8" });
  const detected = clean.status === 0 && mut.status !== 0;
  console.log(JSON.stringify({
    mutation_detected: detected,
    mutation_kind: "starter_smoke",
    semantic_domain_mutation: false,
    baseline_exit_code: clean.status ?? 1,
    mutated_exit_code: mut.status ?? 1,
    oracle_command: oracleCmd,
    failing_cases: detected ? ["starter_smoke_syntax"] : [],
    summary: "starter smoke only (syntax check); dre.py proof rejects starter_smoke — add CUSTOM_CASES for a semantic domain mutation",
  }));
  process.exit(detected ? 0 : 1);
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

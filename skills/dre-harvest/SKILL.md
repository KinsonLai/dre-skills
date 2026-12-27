---
name: dre-harvest
description: Extract patch knowledge into a structured DRE ledger (K-xxx) or produce Clean-room Behavioral Spec Extraction (CBSE) specs from messy legacy code without modifying it. Use during DRE Step 1, or whenever auditing a vibe-coded codebase to capture hidden rules, edge cases, workarounds, and latent bugs before refactoring or rebuilding.
license: MIT
compatibility: Requires Python 3.10+ (stdlib only); read-only access to the target codebase.
metadata:
  version: "3.0.0"
  part_of: "dre"
  requires: "dre"
---

# DRE Harvest — Patch Archaeology & Spec Extraction

**Read-only role.** Do not edit the old core and do not write new core code. Your job is to turn buried patches, edge cases, and weird constants into verifiable propositions with sources.

## Two Outputs — Pick One

1. **Patch Knowledge Ledger (`K-xxx`)** — for `full-core` and `partial` DRE. Details: [references/ledger-schema.md](references/ledger-schema.md).
2. **CBSE Behavioral Spec** — for post-core features where you want observable specs before a clean-room rebuild. Details (including stop conditions & leakage caveats): [references/cbse-checklist.md](references/cbse-checklist.md).

## Six Harvest Passes (Read-Only)

Run `python3 ../dre/scripts/dre.py scan <old_path>` (or `<dre-skill-dir>/scripts/dre.py scan <old_path>`) first to pull candidate markers, complexity hotspots, and git clues, then verify every candidate manually:

1. **History pass:** Read commits touching the target (hotfixes, reverts, long rationales, repeatedly edited lines). Ask: *what incident did this prevent?*
2. **Anomaly pass:** Hunt `TODO`, `FIXME`, `HACK`, `XXX`, `WORKAROUND`, magic numbers, weird timeouts, hardcoded IDs, manual clamps, float epsilons, silent ignores, extra retries.
3. **Boundary pass:** For each input partition (empty, zero, negative, huge, bool-as-int, duplicate, out-of-order, missing key, unknown enum, concurrency, partial failure, timeout, unauthorized), record exact output/error/side effect.
4. **Data pass:** Check schemas, migrations, nullability, defaults, rounding modes, timezones, uniqueness constraints, deletion semantics.
5. **Interface pass:** Check public APIs, CLI flags/exit codes, events, headers, error strings, idempotency keys.
6. **Human pass (last):** Ask the human **only** value/intent/risk questions that code and tests cannot answer. Bundle them with options and a safe default (`preserve`).

## Rules

- Every entry cites at least one checkable source (`commit:<sha>`, `test:<path>::<name>`, `code:<path>:<line>`, `schema:<path>`, `issue:<id>`, `incident:<id>`).
- Never turn speculation into fact: label guesses `E0`/`E1`, verified reproductions `E2`, and dual/differential oracle runs `E3`.
- Keep **bugs separate from features**: suspected bugs that users rely on default to `preserve` + note (do not silently fix). Confirmed bugs to fix go under `intentional-change` with approval and a regression test.
- Flag **dead code / incidental artifacts** separately — never silently drop without evidence of zero callers/traffic and approval.
- Record **cross-feature / cross-boundary interactions** in their own section (missing write checks vs read-layer filters, cancel vs refund, auth vs retry).
- Record what you **actually checked** (`sources_checked`) and what remains **`UNVERIFIED`**. Zero silent drops.
- Never copy secrets, tokens, or PII into any ledger or spec file.

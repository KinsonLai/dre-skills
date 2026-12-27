# Example 1 — 60-Second Lite Rescue on a Single Messy Module

Use this when you have one tangled file or folder you're scared to touch and want one command from clone to a runnable `.dre/` harness.

## 1. One-command scan + runnable starter harness

```bash
python3 ~/.agents/skills/dre/scripts/dre.py quickstart ./src/legacy_calc
```

In seconds this:
1. Scans file count, LOC, `TODO`/`FIXME`/`HACK`/`WORKAROUND` markers, git commits, stack/test-runner hints, and Python **or** JS/TS complexity hotspots.
2. Generates a non-overlapping `.dre/` workspace (`config.json`, `commands.json`, pre-seeded `E0` `ledger.jsonl`, `decisions.jsonl`, `conformance.json`, `benchmark.json`, `structure.json`, `extension.json`, `rollback.json`, and `README.md`) plus a runnable `.dre/starter/` harness (`oracle`, `negative_control`, `differential`, `bench`, `metrics` in `.py` or `.mjs`) — without modifying your source files.
3. Marks generated checks `"starter": true` so `baseline_old` / `negative_control` execute immediately, while `dre.py proof` **refuses to certify** until you replace smoke checks with real `CUSTOM_CASES` and a semantic domain mutation (and remove `"starter": true`).

Preview read-only first with `--dry-run`.

## 2. Isolate, run starter checks, and make it yours

```bash
git checkout -b dre/rescue-calc
python3 ~/.agents/skills/dre/scripts/dre.py archive
python3 ~/.agents/skills/dre/scripts/dre.py audit-commands --strict
python3 ~/.agents/skills/dre/scripts/dre.py run baseline_old
python3 ~/.agents/skills/dre/scripts/dre.py run negative_control
python3 ~/.agents/skills/dre/scripts/dre.py next
```

Add 3–5 real calls and expected outputs to `CUSTOM_CASES` in `.dre/starter/oracle.py` (or `oracle.mjs` — which activates a real semantic domain mutation in `negative_control`), then remove `"starter": true` from `.dre/commands.json` (and `benchmark.json` / `structure.json` if running them). Both `"starter": true` and `starter_smoke` / syntax-only negative-control records are rejected by `dre.py proof` and `check-proof`.

## 3. Prompt your coding agent

> Use the `dre` skill in `full-core` / `lite` mode on `src/legacy_calc` -> `src/calc`.
> First verify the pre-seeded `K-xxx` candidates from `.dre/ledger.jsonl`, run `baseline_old` and `negative_control` before editing, rebuild cleanly in `src/calc`, confirm `firewall` passes (zero AST/pattern hits) and differential tests show 0 unexplained diffs, then stop and report honestly — including anything flat or slower.

## 4. Spot-check in a fresh session

Open a fresh agent session (or hand the PR to a teammate) with the `dre-verify` skill:
- Run `audit-commands` before executing commands.
- Confirm `negative_control` ran the real oracle subprocess and exited non-zero on mutation.
- Confirm `firewall` prints `FIREWALL PASS`.
- Confirm differential tests pass with 0 unexplained diffs.

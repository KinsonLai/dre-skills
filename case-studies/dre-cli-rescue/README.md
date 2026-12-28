# Flagship Case Study: We Rescued Our Own 2,326-Line CLI With DRE

This is the centerpiece proof that DRE works on real, non-toy code: we ran DRE on **`skills/dre/scripts/dre.py` itself** — the 2,326-line monolith that powers this repository.

> **Honesty label:** Everything below is committed in this package so any skeptic can verify every claim locally: the verbatim pre-rescue snapshot ([before/dre.py](before/dre.py), SHA256 `ecb57991...`), the harvested `K-001..K-011` ledger, the 12-case `preserve` oracle, the 19-case differential harness (`12` exact parity + `7` approved v3 changes), the real subprocess negative control (which disables `check_firewall()` in a temp copy), and exported reports under [artifacts/](artifacts/). Every metric below is checked by `python3 scripts/sync_metrics.py --check`.

## Run It Yourself

```bash
python3 case-studies/dre-cli-rescue/run_case_study.py
```

Keep the generated `.dre/` workspace and signed `proof.json` to inspect every hash and log:

```bash
python3 case-studies/dre-cli-rescue/run_case_study.py --workdir /tmp/dre-cli-out
```

## What Actually Happened (Exact Measured Output)

| Dimension | Before (`before/dre.py`) | After (`dre.py` + `dre_cli/`) | Honest Outcome |
|---|---:|---:|---|
| Snapshot SHA256 | `ecb579911c6dcc77...` | 12 Python files (`dre.py` + 11 `dre_cli/*.py` + 10 starter templates) | Verbatim `before/` committed |
| Preserve oracle (`oracle.py`) | `12 / 12 PASS` | `12 / 12 PASS` | Shared subprocess CLI seam |
| Negative control | — | `clean=0 -> mutated=1` | Disabling `check_firewall()` caught by `oracle.py` |
| Differential (`19` cases) | `12` exact `preserve` matches | `7` approved v3 changes (`C1–C7`) | **`0` unexplained diffs** |
| `max_file_lines` *(primary)* | `2,326` | `701` | **`-69.9%`** (`improved`) |
| `max_function_lines` *(primary)* | `230` | `122` | **`-47.0%`** (`improved`) |
| `max_nesting` *(primary)* | `12` | `6` | **`-50.0%`** (`improved`) |
| `max_function_branches` *(primary)* | `87` | `44` | **`-49.4%`** (`improved`) |
| `core_loc` *(total Py, disclosed)* | `2,109` | `3,342` | **`+58.5%`** (more features: JS/TS, starter, doctor/next, hardening) |
| `total_non_empty_with_templates` | `2,115` | `4,231` | Includes 10 runnable starter templates (`.py`/`.mjs`) |
| `core_complexity` *(total branches)* | `563` | `1003` | **`+78.2%`** (total grew with new v3 capabilities) |
| Startup `p50_ms` *(5 samples, local run)* | `164.44 ms` | `152.56 ms` | **`R=0.928`**, CI95 `[0.845, 0.964]` (`inconclusive`)* |
| Extension `X-001` (`lua -e` rule) | `1 file / 3 lines` (`8.03`, in `2,326L` file) | `1 file / 2 lines` (`8.02`, in `262L` file) | Live diff; honest tiny delta, `-88.7%` file scope |
| Standard `dre.py proof` | — | **`STANDARD_PASS`** (`exit 0`) | **`SIGNED`** by `cli-verifier`, `check-proof PASS` |

## Why `standard_pass` (and Honest Caveats)

- **Firewall scope note:** The firewall scans `dre.py` and every module in `dre_cli/*.py` (`0` hits against `before/`). The two starter-template oracle loaders (`starter_templates/py/oracle.py` and `starter_templates/js/oracle.mjs`) legitimately call `spec_from_file_location` / dynamic `import()` to execute the user's configured target module during `quickstart` — they are *not* part of `dre_cli` runtime, and we disclose them explicitly rather than hiding them.
- **Total LOC & startup latency are NOT claimed as headline wins:** Modularizing plus shipping first-class JS/TS analysis, runnable starter harnesses (incl. multi-file Python relative imports, recursive JS/TS negative control, TS/TSX detection), tier-aware proofs, per-check `exit=0` rerun-log block validation, semantic negative-control enforcement, `doctor`/`next`, and teaching errors *increased* total LOC (`+58.5%`) and total branch count (`+78.2%`). While the latest 5-sample local run in [artifacts/bench-report.json](artifacts/bench-report.json) classified startup latency as `inconclusive` (`R=0.928`, CI95 `[0.845, 0.964]`). What *consistently* improved is every per-file and per-function auditability bound (`-25.0%` to `-69.9%`) while preserving `12/12` existing contracts with `0` unexplained diffs.
- **Want to see DRE refuse to sign?** Run [../booking-ledger-rescue/](../booking-ledger-rescue/) (`NOT_YET`, `exit 1`).

## Committed Artifacts (`artifacts/`)

- [before/dre.py](before/dre.py) — exact verbatim 2,326-line pre-rescue monolith
- [artifacts/ledger.jsonl](artifacts/ledger.jsonl) — `K-001..K-007` (`preserve`) + `K-008..K-011` (`intentional-change` v3 upgrades)
- [artifacts/differential-report.json](artifacts/differential-report.json) — 19-case parity & approved-change breakdown
- [artifacts/structure-report.json](artifacts/structure-report.json) — raw before/after AST counts (including total LOC & templates)
- [artifacts/bench-report.json](artifacts/bench-report.json) — interleaved startup samples & bootstrap 95% CI (`inconclusive`)
- [artifacts/extension-report.json](artifacts/extension-report.json) — live diff cost & file-scope lines for `X-001`
- [artifacts/proof-summary.json](artifacts/proof-summary.json) — `standard_pass` bundle SHA256 & negative-control proof

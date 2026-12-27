# Case Study: Booking Ledger Rescue (Honest Mixed Result)

A **self-contained, synthetic multi-file rescue** modeled after recurring latent bugs found in real-world booking and settlement modules (zero third-party dependencies, zero PII, zero external database needed).

> **Honesty label:** This is a reproducible *synthetic* multi-file case study inside this repository — **not** a private company repo dump. It is included specifically so any skeptic can inspect every line of `legacy/`, `core/`, `oracle.py`, `differential.py`, `findings_repro.py`, and rerun the entire DRE lifecycle locally in ~5 seconds. Every metric below matches `artifacts/` and is checked by `python3 scripts/sync_metrics.py --check`.

## Run It Yourself

```bash
python3 case-studies/booking-ledger-rescue/run_case_study.py
```

To keep the generated `.dre/` workspace and inspect `proof.json` or logs:

```bash
python3 case-studies/booking-ledger-rescue/run_case_study.py --workdir /tmp/dre-cs-out
```

## What Happened (Exact Measured Output)

| Dimension | Legacy (`legacy/`) | Reconstructed (`core/`) | Honest Outcome |
|---|---:|---:|---|
| Legacy scan | `6 files, 137 non-empty lines, 9 markers` | — | Multi-file patch pile |
| Preserve oracle | `6 / 6 PASS` | `6 / 6 PASS` | Shared seam adapter |
| Negative control | — | `clean=0 -> mutated=1` | Disables refund in temp copy, invokes `oracle.py` |
| Differential (`201` cases) | `110` exact `preserve` matches | `91` explicitly approved bug-fix diffs (`B1–B6`) | **`0` unexplained diffs** |
| Latent bugs reproduced | **6 bugs (`B1–B6`)** | **6 / 6 fixed** | Verified by `findings_repro.py` |
| Extension drill (`X-001`, late cancel fee) | `2 files / 11 lines` (burden `16.11`) | `1 file / 3 lines` (burden `8.03`) | Computed live from diff |
| `core_loc` *(primary)* | `127` | `312` | **`+145.7%`** (`worse`) |
| `core_complexity` | `42` | `67` | **`+59.5%`** (`worse`) |
| `max_function_lines` *(primary)* | `41` | `44` | **`+7.3%`** (`worse`) |
| Speed `p50_ms` *(primary, local run)* | `0.1834 ms` | `0.5698 ms` | **`R=3.107`**, CI95 `[3.067, 3.179]` (`worse`) |
| Strict `dre.py proof` verdict | — | **`NOT_YET`** (`exit 1`) | `verify` refused to sign! |

## Why This Matters

Clean domain models (`@dataclass(frozen=True)`), explicit transition tables, repository boundaries, and uncapped pagination **cost more lines and microsecond overhead** than mutating raw dicts in place.

Under **Strict** tier, `dre.py proof` refuses to call that `strictly_better` and `dre.py verify` refuses to sign it. Under a human decision in **Standard** tier, you might still choose to ship it as a **correctness + maintainability trade-off** (6 real billing/state bugs fixed, half the extension touchpoints) — **with the slower latency and higher LOC stated out loud**, never buried.

## Committed Artifacts (`artifacts/`)

- [ledger.jsonl](artifacts/ledger.jsonl) — 3 `preserve` (`E3`) + 6 `intentional-change` bug fixes (`B1–B6`)
- [differential-report.json](artifacts/differential-report.json) — exact 201-case breakdown
- [findings-report.json](artifacts/findings-report.json) — `B1–B6` reproduction outputs
- [structure-report.json](artifacts/structure-report.json) — LOC, complexity, max function length
- [bench-report.json](artifacts/bench-report.json) — raw interleaved samples & bootstrap 95% CI
- [extension-report.json](artifacts/extension-report.json) — live diff cost comparison
- [proof-summary.json](artifacts/proof-summary.json) — `not_yet` verdict and exact blockers

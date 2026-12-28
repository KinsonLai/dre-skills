# Honest Evidence Summary

DRE claims only what actual trials support — including flat metrics, slower latencies, and incomplete rebuilds. All real-project details below are anonymized, and every numeric claim for the four bundled suites is verified against committed JSON artifacts by `python3 scripts/sync_metrics.py --check`.

## 1. Runnable Pricing-Core Demo (`demo/run_demo.py`)

Controlled toy benchmark included in this repository (exported artifact: [../demo/artifacts/demo-summary.json](../demo/artifacts/demo-summary.json), Python 3.12.3, Linux, 9 samples):
- **Measured output:** `605/605` differential outputs + exact `ValueError` messages matched; `p50_ms` `1.5058 -> 0.1335 ms` (`R=0.089`, CI95 `[0.087, 0.090]`, `faster`); `p95_ms` `1.5719 -> 0.1869 ms` (`R=0.119`, CI95 `[0.114, 0.124]`, `faster`); `core_loc` `120 -> 87` (`-27.5%`); `core_complexity` `44 -> 31` (`-29.5%`); `X-001` `2 files / 7 lines` (`16.07`) → `1 file / 1 line` (`8.01`); verdict `strictly_better` (`SIGNED`).
- **Why it looks dramatic:** The legacy patch pile (`legacy/validation.py`, `legacy/discounts.py`, `legacy/pricing.py`) contains realistic hotfix leftovers — repeated `json.loads(json.dumps(...))` deep clones, inside-loop `re.compile`, duplicated coupon tuples, and a nested duplicate-SKU scan left over from a removed promo-cap patch. Removing those yields a ~11x speedup. Treat this as a **mechanism test**, not a typical real-world speedup promise.

## 1b. Runnable Multi-File Synthetic Case Study (`case-studies/booking-ledger-rescue/`)

A reproducible 6-file synthetic booking/settlement rescue modeled after recurring latent bugs (`B1–B6`), committed with `legacy/`, `core/`, `oracle.py`, `differential.py`, `findings_repro.py`, `negative_control.py`, `bench.py`, `metrics.py`, and exported `artifacts/`.

Run it yourself: `python3 case-studies/booking-ledger-rescue/run_case_study.py`.

**Exact honest mixed result (synced from `artifacts/`):**
- **Improved:** 6/6 preserve oracle pass; 6/6 latent bugs (`B1–B6`) reproduced & fixed; 201 differential cases (`110` exact matches, `91` approved bug-fix diffs, `0` unexplained); extension drill `X-001` dropped `2 files / 11 lines -> 1 file / 3 lines` (burden `16.11 -> 8.03`).
- **Got WORSE (reported openly):** `core_loc` `127 -> 312` (`+145.7%`), `core_complexity` `42 -> 67` (`+59.5%`), `max_function_lines` `41 -> 44` (`+7.3%`), latency `p50_ms` `0.1834 -> 0.5698 ms` (`R=3.107`, CI95 `[3.067, 3.179]`, `worse`).
- **Result:** Strict `dre.py proof` honestly exits `1` with **`NOT_YET`** and `dre.py verify` **refuses to sign**.

## 1c. Flagship Self-Rescue Case Study (`case-studies/dre-cli-rescue/`)

We ran DRE on our own 2,326-line `skills/dre/scripts/dre.py` monolith — committed verbatim at `case-studies/dre-cli-rescue/before/dre.py` (SHA256 `ecb579911c6dcc77...`) — and reconstructed it into a 25-line shim + `dre_cli/` (12 Python modules + 10 standalone starter templates).

Run it yourself: `python3 case-studies/dre-cli-rescue/run_case_study.py`.

- **Behavior preserved:** `12/12` preserve CLI contract checks match; `7/7` approved v3 changes (`C1–C7`) pass; `0` unexplained diffs; real subprocess negative control (disabling `check_firewall()`) caught `clean=0 -> mutated=1`.
- **Auditability improved:** `max_file_lines` `2,326 -> 701` (`-69.9%`), `max_function_lines` `230 -> 122` (`-47.0%`), `max_nesting` `12 -> 6` (`-50.0%`), `max_function_branches` `87 -> 44` (`-49.4%`).
- **Honest trade-offs (not hidden):** Total `core_loc` grew `2,109 -> 3,342` (`+58.5%`, `4,231` non-empty incl. starter templates) and total branches grew `563 -> 1003` (`+78.2%`) due to adding JS/TS support, runnable starter harnesses, per-check `exit=0` rerun-log verification, `doctor`/`next`, teaching errors, and semantic negative-control enforcement. Startup `p50_ms` was `164.44 -> 152.56 ms` (`R=0.928`, CI95 `[0.845, 0.964]`) on this local 5-sample run *(classified `inconclusive`, so startup speed is not claimed as a guarantee)*.
- **Result:** Standard `dre.py proof` passed (`STANDARD_PASS`, signed by `cli-verifier`, `check-proof PASS`).

## 1d. Multi-Fixture, Multi-Seed Deterministic Ablation (`case-studies/naive-vs-dre-ablation/`)

A zero-API-key, committed deterministic fixture ablation across **3 domains** (`billing`, `shipping`, `inventory`), **20 undocumented hidden rules**, **262 structured grid cases**, and **3 RNG seeds (`101, 202, 303`; 450 seeded cases total)**.

Run it yourself: `python3 case-studies/naive-vs-dre-ablation/run_ablation.py`.

- **Happy-path tests:** `12/12` pass on `legacy`, `naive`, and `dre` across all 3 domains.
- **Silent regressions shipped without DRE:** Naive clean rewrites (`168` total LOC) silently ship **`20/20` hidden-rule regressions** (`212/262` grid mismatches, `345/450` seeded mismatches — seed `101`: `116/150`, `202`: `122/150`, `303`: `107/150`).
- **Caught by DRE:** DRE differential oracles catch **`20/20`** on the naive rewrites pre-ship; DRE reconstructions (`224` total LOC vs `204` legacy — openly longer than naive!) ship **`0/20` regressions** (`0/262` grid, `0/450` seeded) with all 3 firewalls `PASS` and all 3 subprocess negative controls `clean=0 -> mutated=1`.
- **Explicit limitation:** Deterministic fixture ablation, *not* a randomized multi-model LLM trial (tracked on `ROADMAP.md`).

## 2. Anonymized Game-Engine Trial (Core Rebuild)

A text-based RPG adjudication engine rebuilt with a registry-driven core alongside the untouched original *(historical anonymized trial, not bundled as executable code)*:

| Check | Result |
|---|---|
| Oracle parity | **64 / 64** matched |
| Differential rounds | **6,400 rounds, 0 divergence** |
| End-to-end 100-input sandbox test | 0 context-pollution, state-conservation, secret-leak, or boundary failures on both sides |
| Extension drill | **6 touchpoints (old) -> 2 touchpoints (new)** |
| Largest function | **699 lines -> 97 lines** |
| **Core LOC (neutral)** | **Roughly flat** |
| **Latency (negative)** | **~10% slower** (microsecond scale) |
| **Shared UX flaws outside core** | **Unchanged** (stale templates, misrouted intents, dropped compound actions, unanswered status queries) |
| **Narrative consistency** | **Unproved** (single stochastic LLM run, no fixed seed) |

**Takeaway:** Evidence supports *behavioral preservation + lower extension cost*, **not** "automatically faster", "automatically fewer lines", or "automatically a better game".

## 3. Anonymized Full-Stack Web App Audit & Partial Rebuild

Auditing all **21 server actions** and an **884-line query module** against a behavioral ledger/spec in a full-stack booking app *(historical anonymized trial, not bundled as executable code)*:

- **19 real latent bugs surfaced (`B1–B19`)**, including:
  - Missing booking-window check on write (`B1`)
  - Idempotency branch masked by availability check so retries failed as "taken by someone else" (`B2`)
  - Cancel, merchant cancel, and cron expiry never refunded credits or released coupon redemptions (`B3`)
  - Concurrent status updates never checked affected row counts, letting race losers report success and send emails/rewards (`B4`)
  - Incomplete rollback left consumed coupon redemptions behind (`B5`)
  - Zero-row credit debit ignored and count-then-insert coupon limit non-atomic (`B6`)
  - Missing query select columns broke notification emails (`B7`)
  - Silent coupon ignore during fee waivers and `NaN` propagation (`B8`)
  - Testing-mode gate only on send step + fail-open setting fetch (`B9`)
  - `listUsers` capped at first 1,000 accounts (`B10`)
  - Unsigned verification cookie (`B11`)
  - Concurrent signup finish overwrote profile and double-granted welcome credits (`B12`)
  - Approval/reject race issued dual tokens and left rejected applicants' invites valid (`B13`)
  - Schema field mismatch caused a create action to fail silently forever (`B14`)
  - Non-atomic delete-then-insert risked losing rules/tiers (`B15`)
  - Manual upsert resurrected already-booked slots and regen race unlocked active bookings (`B16`)
  - In-app pagination over capped fetch caused total/page mismatch (`B17`)
  - Overlapping fee waivers caused runtime 500 throws on checkout (`B18`)
  - Admin delete/disable did not cascade to pending bookings, active flags, referrals, or login/checkout checks (`B19`)
- **Partial transaction-layer rebuild** (guided by spec behind a firewall, no old action implementation code fed to implementer):
  - **42 / 42** characterization tests passed.
  - Weekend-surcharge extension drill (logic layer only): **4 files / 7 hunks / 15 lines (old, measured) -> 1 file / 1 touchpoint (new)**.
- **Explicit limitations (why `strictly_better` was NOT claimed):**
  - Rebuilt transaction layer ran against an **in-memory store**, not a real relational database (e.g., Postgres).
  - UI, DB schema, email templates, and page query layers were **not** rebuilt.
  - Old suite (63 unit tests) and new suite (42 characterization tests) were *different* suites — no direct old-vs-new function differential across interfaces.
  - **5 items** remained `UNVERIFIED`.
  - Spec-extraction **ablation** was skipped due to cost.

## Bottom Line

DRE is strongest at **not losing hidden knowledge, surfacing latent bugs during harvest, enforcing firewalls, and cutting extension cost** — not at guaranteeing smaller LOC or faster runtime. Always report negative and inconclusive results alongside positive ones.

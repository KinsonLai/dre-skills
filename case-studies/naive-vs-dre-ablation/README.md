# Multi-Fixture, Multi-Seed Ablation: Naive Clean Rewrite vs DRE

A **zero-API-key, deterministic controlled fixture ablation** across **3 distinct domains** (`billing`, `shipping`, `inventory`) and **3 fixed RNG seeds (`101, 202, 303`)**, showing why "passes the clean rewrite's happy-path tests" still silently ships hidden-rule regressions — and how DRE's `K-xxx` ledger + differential oracle + firewall + negative control catches every one of them before cutover.

> **Honesty label:** Every `naive` rewrite is a **committed deterministic fixture** written from a typical high-level spec (NOT a randomized multi-model LLM trial). Any skeptic can inspect every line and rerun all 3 domains + 3 seeds locally in ~2 seconds. Running blinded multi-model LLM ablations across several coding agents remains on [ROADMAP.md](../../ROADMAP.md). Every metric below matches [artifacts/ablation-report.json](artifacts/ablation-report.json) and is checked by `python3 scripts/sync_metrics.py --check`.

## Run It Yourself

```bash
python3 case-studies/naive-vs-dre-ablation/run_ablation.py
```

## Exact Results Across 3 Domains × 3 Seeds (`101, 202, 303`)

| Fixture | Domain & Hidden Rules | Happy-path (all) | Naive regressions | Naive grid diffs | Naive seeded (`101 / 202 / 303`) | DRE regressions / diffs | Firewall / Neg-ctrl | LOC (leg / naive / dre) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`billing`** (`legacy_billing/`) | Renewal & proration (`R1–R8`, 8 rules) | `4 / 4` | **`8 / 8`** | `86 / 104` | `44 / 41 / 38` (`150`) | **`0 / 8`** (`0` / `0`) | `PASS` / `0->1` | `99` / `76` / `90` |
| **`shipping`** (`fixtures/shipping/`) | Multi-zone & hazmat (`S1–S6`, 6 rules) | `4 / 4` | **`6 / 6`** | `72 / 102` | `37 / 36 / 29` (`150`) | **`0 / 6`** (`0` / `0`) | `PASS` / `0->1` | `56` / `46` / `73` |
| **`inventory`** (`fixtures/inventory/`) | FIFO lot allocation (`I1–I6`, 6 rules) | `4 / 4` | **`6 / 6`** | `54 / 56` | `35 / 45 / 40` (`150`) | **`0 / 6`** (`0` / `0`) | `PASS` / `0->1` | `49` / `46` / `61` |
| **Aggregate** | **20 hidden rules** | **`12 / 12`** | **`20 / 20`** | **`212 / 262`** | **`345 / 450`** | **`0 / 20`** (`0` / `0`) | **3/3 `PASS`** / **3/3 `0->1`** | **`204`** / **`168`** / **`224`** |

Seeded totals across all 3 fixtures (`150` cases per seed): seed `101` = `116/150` naive mismatches, seed `202` = `122/150`, seed `303` = `107/150` — DRE = `0/150` on every seed.

## Note on What This Proves (and Doesn't)

- **Proves:** Happy-path unit tests are blind to undocumented boundary/ordering/coercion/idempotency rules across unrelated domains (billing math, shipping policy, stateful FIFO allocation), and DRE's ledger + differential oracle catches 100% of those silent divergences pre-ship — even on the naive rewrites themselves.
- **Honest LOC trade-off:** Aggregate `dre` LOC (`224`) is openly *higher* than both `legacy` (`204`) and `naive` (`168`). DRE buys parity and auditability, not guaranteed line-count reduction.
- **Does NOT prove:** That every LLM always makes these exact 20 mistakes on every repo (multi-model LLM trials remain on `ROADMAP.md`).

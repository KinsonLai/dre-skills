# Evidence

These are the numbers behind the claims in the [README](../README.md). The headline figures here are checked against the committed JSON artifacts by `python3 scripts/sync_metrics.py --check`, so if a number drifts from the artifacts, the check fails instead of quietly going stale.

Read the caveats as part of the result. The ablation uses fixed fixtures, not live models. The pricing demo gets its speedup from removing accidental deep clones. One case study below ends in `NOT_YET` on purpose: the rewrite fixed the bugs and still was not good enough to sign.


---

## The short version



| Signal | Result |
|---|---|
| **Multi-fixture, multi-seed ablation** | Across **3 domains × 3 seeds (`101, 202, 303`)** (`12/12` happy-path pass on all variants), naive clean rewrites silently ship **`20 / 20` hidden-rule regressions (`212 / 262` grid, `345 / 450` seeded)**; DRE ships **`0 / 20`** (`0` grid, `0` seeded) — while using more total LOC (`224` vs `204` legacy / `168` naive).* |
| **We rescued our own 2,326-line CLI** | Committed [before/dre.py](../case-studies/dre-cli-rescue/before/dre.py), `19`-case diff (`12` preserve + `7` v3, `0` unexplained), `max_file` `2326→701` (`-69.9%`), `max_fn` `230→122` (`-47.0%`), `branches` `87→44` (`-49.4%`) — *plus* `+58.5%` total LOC & `+78.2%` total branches. |
| **Refuses to sign bad results** | [booking-ledger-rescue](../case-studies/booking-ledger-rescue/README.md) fixes `6/6` bugs (`0` unexplained diffs) yet exits **`NOT_YET`** (`LOC` `+145.7%`, `p50` `R=3.107`, CI95 `[3.067, 3.179]`) — `dre.py verify` **refuses to sign**. |
| **Zero deps, runnable starter** | One command (`dre.py quickstart`) scaffolds a runnable Python (relative-import aware) or JS/TS (recursive; `.ts` runner detection, `.tsx` guidance only) starter harness, while blocking proof on `"starter": true` or `starter_smoke` syntax-only negative controls. |

*\*Deterministic controlled fixture ablation (zero API keys, not a multi-model LLM trial) — rerun in ~2s via `python3 case-studies/naive-vs-dre-ablation/run_ablation.py`. The headline metrics here and in the README are checked against committed artifacts by `python3 scripts/sync_metrics.py --check`.*

![Animated terminal demo of quickstart, dre.py self-rescue, pricing demo, multi-fixture ablation, and NOT_YET run](assets/demo-terminal-animated.svg)

---

---

## The four suites you can rerun

We ship **four** runnable end-to-end suites, each backed by committed JSON artifacts under `artifacts/`: our **own rescued CLI**, a **3-domain × 3-seed naive-vs-DRE ablation**, a **pricing mechanism demo**, and a **multi-file booking rescue that returns `NOT_YET`**.

### A. Flagship Case Study — We Rescued Our Own 2,326-Line CLI ([case-studies/dre-cli-rescue/](../case-studies/dre-cli-rescue/README.md))

Exact run rescuing `before/dre.py` (SHA256 `ecb579911c6dcc77...`) into `dre.py` (25-line shim) + modular `skills/dre/scripts/dre_cli/` (12 Python modules + 10 standalone starter templates):

| Dimension | Before (`before/dre.py`) | After (`dre.py` + `dre_cli/`) | Outcome |
|---|---:|---:|---|
| Preserve oracle (`oracle.py`) | `12 / 12 PASS` | `12 / 12 PASS` | Subprocess CLI contract parity |
| Negative control | — | `clean=0 -> mutated=1` | Disabling `check_firewall()` caught |
| Differential (`19` cases) | `12` preserve matches | `7` approved v3 changes (`C1–C7`) | **`0` unexplained diffs** |
| `max_file_lines` *(primary)* | `2,326` | `701` | `2326→701` (**`-69.9%`**, `improved`) |
| `max_function_lines` *(primary)* | `230` | `122` | `230→122` (**`-47.0%`**, `improved`) |
| `max_nesting` *(primary)* | `12` | `6` | `12→6` (**`-50.0%`**, `improved`) |
| `max_function_branches` *(primary)* | `87` | `44` | `87→44` (**`-49.4%`**, `improved`) |
| `core_loc` *(disclosed)* | `2,109` | `3,342` (`4,231` w/ templates) | **`+58.5%`** (JS/TS, starter, doctor/next, hardening) |
| `core_complexity` *(total branches)* | `563` | `954` | **`+78.2%`** (total grew w/ new features) |
| Startup `p50_ms` *(5 samples, local run)* | `164.44 ms` | `152.56 ms` | **`R=0.928`**, CI95 `[0.845, 0.964]` (`inconclusive`)* |
| Standard `dre.py proof` | — | **`STANDARD_PASS` (`exit 0`)** | **`SIGNED` by `cli-verifier`, `check-proof PASS`** |

*\*Local Linux run recorded in [artifacts/bench-report.json](../case-studies/dre-cli-rescue/artifacts/bench-report.json). Startup latency across 5 samples is noisy and the latest run is `inconclusive` — not claimed as a headline guarantee.*

### B. Multi-Fixture, Multi-Seed Ablation — Naive Clean Rewrite vs DRE ([case-studies/naive-vs-dre-ablation/](../case-studies/naive-vs-dre-ablation/README.md))

A deterministic, zero-API-key ablation across **3 distinct domains** (`billing`, `shipping`, `inventory`), **20 undocumented hidden rules**, **262 structured grid cases**, and **3 RNG seeds (`101, 202, 303`; 450 seeded cases total)**:

| Fixture | Happy-path (all) | Naive regressions | Naive grid diffs | Naive seeded (101 / 202 / 303) | DRE regressions / diffs | LOC (leg / naive / dre) |
|---|---:|---:|---:|---:|---:|---:|
| `billing` (`8` rules) | `4 / 4` | **`8 / 8`** | `86 / 104` | `44 / 41 / 38` (`150`) | **`0 / 8`** (`0` / `0`) | `99` / `76` / `90` |
| `shipping` (`6` rules) | `4 / 4` | **`6 / 6`** | `72 / 102` | `37 / 36 / 29` (`150`) | **`0 / 6`** (`0` / `0`) | `56` / `46` / `73` |
| `inventory` (`6` rules) | `4 / 4` | **`6 / 6`** | `54 / 56` | `35 / 45 / 40` (`150`) | **`0 / 6`** (`0` / `0`) | `49` / `46` / `61` |
| **Aggregate (`3` domains)** | **`12 / 12`** | **`20 / 20`** | **`212 / 262`** | **`345 / 450`** | **`0 / 20`** (`0` / `0`) | `204` / `168` / `224` |

*Note:* Naive rewrites are shorter (`168` vs `224` LOC), yet silently ship every single hidden-rule regression while passing `12/12` happy-path tests. All 3 DRE reconstructions pass `dre.py firewall` and subprocess semantic negative control (`0->1`). **Explicit limitation:** committed deterministic fixtures, *not* a randomized multi-model LLM trial (tracked in [ROADMAP.md](../ROADMAP.md)).

### C. Pricing-Core Mechanism Demo (`demo/run_demo.py`)

A 3-file vibe-coded patch pile containing repeated `json.loads(json.dumps(...))` deep clones, inside-loop `re.compile`, duplicated coupon tables, and a leftover duplicate-SKU scan. Exported artifact: [demo/artifacts/demo-summary.json](../demo/artifacts/demo-summary.json) (Python 3.12.3, Linux, 9 samples):

| Check | Result |
|---|---|
| `Command audit` | `AUDIT-COMMANDS PASS` (argv-only, `shell=False`) |
| `Negative-control gate` | Free-text note **rejected** by `proof`; real subprocess clean=`0` → mutated=`1` (`vip_free_shipping, vip_bulk_order`) |
| `Differential` | `605 / 605` outputs + exact `ValueError` messages matched |
| `AST + pattern firewall` | Direct `from legacy` **and** `import importlib as il; il.import_module('leg' + 'acy.pricing')` caught (`exit 1`); clean core `PASS` |
| `Speed p50_ms` / `p95_ms`* | `1.5058 -> 0.1335 ms` (`R=0.089`, `faster`) / `1.5719 -> 0.1869 ms` (`R=0.119`, `faster`) |
| `core_loc` / `core_complexity` | `120 -> 87` (`-27.5%`) / `44 -> 31` (`-29.5%`) |
| `Extension X-001` (`STUDENT15`) | Old `2 files / 7 lines` (`16.07`) → New `1 file / 1 line` (`8.01`) |
| `Self-sign + tamper` | `builder` & `operator` rejected; per-check `exit=0` rerun log `SIGNED`; 1-byte edit → `check-proof FAIL` |

*Static snapshot:* [assets/demo-terminal.svg](assets/demo-terminal.svg). *Caveat:* Speedup comes from removing accidental JSON deep-cloning & nested SKU scanning — not a typical promise.

### D. Multi-File Synthetic Case Study — Honest `NOT_YET` ([case-studies/booking-ledger-rescue/](../case-studies/booking-ledger-rescue/README.md))

| Dimension | Legacy | Reconstructed | Outcome |
|---|---:|---:|---|
| Preserve oracle & neg-ctrl | `6/6 PASS` | `6/6 PASS` | Subprocess neg-ctrl clean=`0` → mutated=`1` |
| Differential (`201` cases) | `110` matches | `91` approved fixes (`B1–B6`) | **`0` unexplained diffs** |
| Latent bugs reproduced | **6 bugs (`B1–B6`)** | **6 / 6 fixed** | Verified by `findings_repro.py` |
| Extension `X-001` (late cancel fee) | `2 files / 11 lines` (`16.11`) | `1 file / 3 lines` (`8.03`) | Halved touchpoints |
| `core_loc` / `core_complexity` / `max_fn` | `127` / `42` / `41` | `312` / `67` / `44` | **`+145.7%` / `+59.5%` / `+7.3%` (`worse`)** |
| Speed `p50_ms` *(primary, local run)* | `0.1834 ms` | `0.5698 ms` | **`R=3.107`**, CI95 `[3.067, 3.179]` (`worse`) |
| Strict `dre.py proof` | — | **`NOT_YET` (`exit 1`)** | `dre.py verify` **refused to sign** |

See [examples/EVIDENCE.md](../examples/EVIDENCE.md) for two additional anonymized real-world trials (flat LOC, ~10% slower microsecond latency, 19 surfaced bugs, and unverified limits).

---

---

## How this differs from incremental-refactor skills

Existing agent skills already cover incremental refactoring well (`taming-legacy-code`, `legacy-code-refactoring`, `clean-code`). DRE targets a different failure mode:

| Dimension | Incremental-refactor skills | `dre-skills` (DRE) |
|---|---|---|
| **Goal** | Improve structure *in place* while keeping the skeleton | Safely *destruct and replace* a patch-heavy core (or one hot slice) |
| **Hidden patch rules** | Tests + small edits | Explicit `K-xxx` ledger (`E0–E3`), bug-vs-feature separation, decision queue |
| **Old-core boundary** | Gradual edits in same files | Non-overlapping path + **Python AST & JS/TS import firewall** + tested Go/Rust/Java `re:` recipes (+ `blast-radius`) |
| **Oracle proof** | Test suite passes | Shared oracle + **semantic subprocess negative control** + differential parity |
| **Tier-aware proofs** | Same checklist for everything | `lite_pass` / `standard_pass` / `strictly_better` / `not_yet` (rejects `starter: true` & `starter_smoke`) |
| **Verification trust** | Same-session review | Clean packet (**no `.git`**), **command audit**, role separation, **per-check `exit=0` rerun-log blocks** |

---

---

## Security and trust, including the limits

- **No `shell=True` by default:** Argv lists execute with `shell=False`. String commands require BOTH `"shell": true` AND `--allow-shell` (recorded as `shell_used: true`).
- **Hardened `audit-commands --strict`:** Flags `shell: true`, **`python3 -c`**, **`node -e` / `--eval` / `-p`**, `deno eval`, `ruby/perl/php -e`, **network tools & one-liners** (`curl`, `wget`, `urllib.request`, `requests.get`, `fetch(`, `http.request`, `socket.connect`), **file-write/delete one-liners** (`write_text`, `open(..., 'w')`, `fs.writeFileSync`, `shutil.rmtree`, `os.remove`, `rmSync`), secret env refs, and `..` path escapes.
- **Static firewall (NOT a sandbox):** Built-in comment-aware parsers cover **Python** (AST: imports, aliases, relative imports, `importlib`/`__import__`/`runpy`/`sys.modules`/`getattr`/`exec`/`eval`) and **JS/TS** (ESM `import`/`export ... from`, side-effect imports, CJS `require`/aliases/`module.require`/`createRequire`/constant folding, dynamic `import()`, relative paths, `eval`/`new Function`). For **Go, Rust, and Java**, [safety-and-oracles.md](../skills/dre/references/safety-and-oracles.md) documents tested line-based `forbidden_patterns` regex recipes (NOT comment-safe AST parsers — those remain on [ROADMAP.md](../ROADMAP.md)).
- **Per-check `exit=0` rerun logs & semantic neg-controls:** `verify --rerun-log` parses `$ <command>` blocks, rejects prose-only logs, dummy `echo` headers, missing `exit=0`, stuffed single-block echoes, or any failing exit, binding each required check to its own distinct passing block. `proof` and `check-proof` reject `starter_smoke`, syntax-only, or magic-string negative controls.
- **No `.git` in verifier packets:** `pack-verifier` strips `.git` while saving `.dre/blast-radius-snapshot.json` (SHA256 manifest cross-checked against `proof.json`). It also excludes secret files/dirs (`.env*`, `*.pem`/`*.key`, credential/secret-named files, `.aws`/`.ssh`/…) and **never follows symlinks** — inside, outside, or dangling links are excluded and counted in the output.
- **Proof audits first, re-executes, then binds the tree:** `dre.py proof` runs `audit-commands` before executing anything (flagged commands are never run), then re-runs `baseline_old`, `baseline_new`, `differential`, and `negative_control` itself at seal time — recorded `results.json`/logs are never trusted as input, so a fabricated log cannot substitute for a real oracle. The sealed bundle hash-binds the exact source tree (code, oracle, tests; secrets by name only, symlinks by target), so editing any of it after signing fails `check-proof`. Signing requires a per-check `exit=0` rerun transcript on **every** tier.
- **Limit:** This proves the configured commands ran and the tree has not changed since sealing. It does **not** prove the verifier is a distinct human/agent (independence is attested via `--confirm-independent`, not proven), that the configured commands are meaningful, or that colluding parties did not fabricate the whole workspace. No local CLI stops that. See [SECURITY.md](../SECURITY.md) to report vulnerabilities.

---

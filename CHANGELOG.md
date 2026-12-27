# Changelog

All notable changes to `dre-skills` are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- **Merge-gate positioning + proof card:** README/docs first screen narrowed to "don't merge the AI's rewrite of your legacy billing code until it proves it kept the weird rules" (dense metrics/anti-gaming tables demoted below the quickstart; "zero setup cliff" claim dropped). New `dre.py card` renders `.dre/proof.json` as a shareable Markdown receipt for PR descriptions (verdict, blockers, bundle hash, honest limits; no tracking/watermark).

### Fixed
- **Publish-prep hardening (post Round 8 review):** src-layout firewall bypass closed (`src/legacy_billing` now forbids `legacy_billing.*` imports, including stale configs; similar names not false-positived); `dre.py proof` audits commands before executing anything, so flagged commands never run at proof time; lite-tier optional benchmark/structure/extension metrics are recorded but no longer block `lite_pass`; `.tsx` claims narrowed to detection/guidance only (starter does not execute JSX). Regression tests in `tests/test_publish_prep.py`.
- **Quickstart edges + audit gate:** quickstart on a directory literally named `legacy` no longer false-positives the firewall on innocent docstrings; quickstart on the repo root refuses instead of writing `.dre/` outside the repo; `audit-commands` medium/high findings now block `dre.py proof` instead of only being recorded. Regression tests in `tests/test_round8_positioning.py`.
- **Fail-closed hardening round 2 (clean-review P0/P1s):** sealed `config_sha256` (post-proof verifier/tier swaps fail `verify`/`check-proof`); partial blast-radius fails closed without `.git`/snapshot evidence (proof and pack); firewall fails closed on non-UTF-8/unreadable/symlinked core files; configured core paths under `build/`/`node_modules/` are hash-bound and packed; `pack-verifier --force` refuses ancestors and non-packet directories; dead `packet.py` removed as dead code and reborn as the real pack/manifest module; `sync_metrics.py --check` now re-measures live `dre_cli` code and fails when flagship artifacts drift from it. Regression tests in `tests/test_round7_hardening.py`.
- **Proof/packet hardening (clean-review P0s):** `dre.py proof` now re-executes `baseline_old`/`baseline_new`/`differential`/`negative_control` at seal time instead of trusting recorded `results.json`/logs (fabricated logs with no real oracle can no longer reach a signed PASS); the sealed bundle hash-binds the exact source tree (`source_manifest`), so post-sign edits to code, oracle, or tests fail `check-proof`; `pack-verifier` excludes secret files/dirs (`.env*`, keys, credential/secret-named) and never follows symlinks (outside or dangling). Signing now requires a `--rerun-log` transcript on every tier. Regression tests in `tests/test_proof_hardening.py`.
- **Single source of truth & metric-drift guard (P1):** Added `demo/artifacts/demo-summary.json` (`demo/run_demo.py --export-artifacts`), refreshed all canonical artifacts, and added `scripts/sync_metrics.py` (`--check`) + `tests/test_metrics_sync.py` generating `assets/demo-terminal*.svg`, mirroring `docs/assets/`, and failing on any metric drift or stale claim across `README.md`, `docs/index.html`, `examples/EVIDENCE.md`, `PUBLISH_CHECKLIST.md`, case-study READMEs, and SVGs. Fixed suite count (`four`), stale self-rescue metrics, booking latency drift, and stale v2 `configured: false` prose in `examples/01-lite-module-rescue.md`.
- **Per-check `exit=0` rerun-log block binding (P1):** Hardened `validate_rerun_log()` in `dre_cli/verify.py` so every required check must bind to its own distinct `$ <command>` block containing an explicit `exit=0` line (ignoring dummy `echo`/`printf`/`cat`/`true` headers and rejecting prose-only logs, stuffed single-block echoes, missing exits, failing exits, or explicit `FAIL` / `"mutation_detected": false` outputs).
- **GitHub Pages `/docs` root compatibility (P0):** Mirrored all SVG assets under `docs/assets/` and removed every `../` escape from `docs/index.html` so serving `docs/` as root resolves every asset and link with HTTP 200. Added an automated local-HTTP-server test and asset-mirror sync check.
- **Recursive JS/TS starter negative control (P1):** `starter_templates/js/negative_control.mjs` now walks nested directories recursively via shared `walkFiles()` and handles empty file lists cleanly without crashing.
- **Semantic domain mutation gate (P1):** Closed the starter syntax/magic-string loophole. Removed `__DRE_BROKEN_MUTATION__` from `oracle.mjs` / `negative_control.mjs` and replaced syntax-only mutation when `CUSTOM_CASES` is populated with valid, importable semantic domain mutations in both Python and JS/TS starter negative controls. `dre.py proof` and `dre.py check-proof` now reject `starter_smoke` / parse-only / magic-string negative-control evidence even if `"starter": true` is removed.
- **Multi-file Python relative imports & TS/TSX runner detection (P1):** `starter_templates/py/oracle.py` loads multi-file Python packages with unique isolated synthetic package names so relative imports (`from .helpers import ...`, `from ..common import ...`) resolve reliably across `old`, `new`, and temp mutated copies. `starter_templates/js/oracle.mjs` and `dre.py quickstart` detect `.ts` runner needs (Node native strip-types, `tsx`, `ts-node`, `tsc`); `.tsx` is detection/guidance only, not executed by the starter.
- **Stale documentation:** Updated `skills/dre/references/verification.md`, `skills/dre/references/safety-and-oracles.md`, `examples/01-lite-module-rescue.md`, and `CONTRIBUTING.md` to match v3 behavior (tier-aware verdicts, per-check `exit=0` rerun-log blocks, semantic negative controls, Go/Rust/Java regex recipes, 11-module `dre_cli/`, and fast vs full test suites).

### Added
- **Anti-gaming novelty framing & Go/Rust/Java tested recipes:** Made classic prior art vs `dre-skills` anti-gaming innovations unmistakable in `README.md`, `docs/index.html`, and `skills/dre/SKILL.md`, and documented tested line-based `forbidden_patterns` regex recipes for Go, Rust, and Java (honestly labeled as not comment-safe AST parsers).
- **Multi-fixture, multi-seed ablation:** Expanded `case-studies/naive-vs-dre-ablation/` to 3 domains (`billing`, `shipping`, `inventory`), 20 hidden rules, 262 structured grid cases, and 3 RNG seeds (`101, 202, 303`; 450 seeded cases total), all zero-API-key deterministic fixtures with honest aggregate LOC (`204` legacy / `168` naive / `224` DRE).
- **Community & launch files:** Added `SECURITY.md`, `CODE_OF_CONDUCT.md`, `CHANGELOG.md`, `ROADMAP.md`, `.github/ISSUE_TEMPLATE/`, and `.github/pull_request_template.md`.
- **Fast/full test suite modes:** Deduplicated repeated end-to-end demo setups and added adaptive fast/full benchmark modes (`DRE_FULL_TESTS=1` documented for full iteration counts).

## [3.0.0]

### Added
- **Flagship self-rescue case study (`case-studies/dre-cli-rescue/`):** Rescued the 2,326-line `dre.py` monolith into a 25-line shim + modular `skills/dre/scripts/dre_cli/` package with committed `before/dre.py`, `K-001..K-011` ledger, 19-case differential proof, negative control, and signed `STANDARD_PASS` proof.
- **Zero-cliff `quickstart`:** Generates immediately runnable Python (`.py`) or JS/TS (`.mjs`) starter harnesses under `.dre/starter/`, tagged `"starter": true`.
- **First-class JS/TS support:** Comment-safe ESM/CJS/dynamic `import()` firewall, JS/TS hotspot scanner, and `package.json`/lockfile stack detection.
- **Hardened verification & safety:** Tier-aware proof verdicts (`lite_pass` / `standard_pass` / `strictly_better` / `not_yet`), content-verified rerun logs, `audit-commands --strict` inline/network/file-write checks, `doctor`/`next` guidance, and teaching errors.
- **Launch polish:** Animated terminal SVG, local SVG badges, zero-CDN `docs/` landing page, `.claude-plugin/` manifests, cross-OS installers (`install.sh`, `install.ps1`), and cross-OS GitHub Actions CI.

## [2.0.0]

### Added
- Non-honor-system `dre.py` proof bundle (`bundle_sha256`), subprocess negative-control verification, `pack-verifier` (strips `.git`, preserves SHA256 `blast-radius` snapshot), argv-only default execution (`shell=False`), Python AST firewall, and synthetic `booking-ledger-rescue` honest `NOT_YET` case study.

## [1.0.0]

### Added
- Initial portable `SKILL.md` bundle (`dre`, `dre-harvest`, `dre-verify`), progressive rigor tiers (`lite` / `standard` / `strict`), runnable pricing-core demo, and anonymized evidence summary.

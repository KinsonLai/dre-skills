# Publish Checklist

Launch checklist for the public repository.
*(Published 2026-12-28 as https://github.com/KinsonLai/dre-skills after full QA: 62 tests OK, sync/validate PASS, privacy audit clean, internal files excluded via .gitignore. Remaining open items below are post-publish steps.)*

## 1. Repository Placeholders & Identity
- [x] Replace `<owner>` in `README.md` with the actual GitHub username (`KinsonLai`).
- [x] Confirm `LICENSE` copyright line matches your chosen entity/name (`Copyright (c) 2026 KinsonLai`).
- [ ] Decide repository name (default: `dre-skills`) and topics (`agent-skills`, `claude-code`, `codex`, `refactoring`, `legacy-code`, `differential-testing`, `typescript`).
- [ ] Enable GitHub Pages serving from `/docs` on `main` so `docs/index.html` goes live cleanly.

## 2. Post-Publish Badges
CI and stars badges are live in `README.md`. Add the release badge once the first GitHub Release exists:

```markdown
[![Release](https://img.shields.io/github/v/release/KinsonLai/dre-skills)](https://github.com/KinsonLai/dre-skills/releases)
```

## 3. Privacy & Trace Audit
- [x] Confirm zero private project names, local absolute paths, usernames, internal model/tool names, API keys, tokens, or personal logs exist anywhere in the repo (including git history if initializing a new repo).
- [x] Confirm `examples/EVIDENCE.md` and `README.md` describe only anonymized, accurate trial findings (including negative/flat/inconclusive results).
- [x] Confirm no internal logs, scratch files, `.dre/`, `__pycache__/`, or temporary audit files are included.

## 4. Technical Verification
- [x] `python3 scripts/validate_skills.py` -> exit `0`.
- [x] `python3 scripts/sync_metrics.py --check` -> exit `0` (all docs, SVGs, and `docs/assets/` match committed JSON artifacts).
- [x] `python3 -m unittest discover -s tests -v` -> all pass (fast default mode, ~100s on shared CPU; also run `DRE_FULL_TESTS=1` before release).
- [x] `python3 case-studies/dre-cli-rescue/run_case_study.py` -> exit `0` (`STANDARD_PASS`, signed).
- [x] `python3 case-studies/naive-vs-dre-ablation/run_ablation.py` -> exit `0` (`20/20` silent regressions caught across 3 domains × 3 seeds, `0/20` in DRE).
- [x] `python3 demo/run_demo.py` -> exit `0` (`STRICTLY_BETTER`, signed); rerun with `--export-artifacts` + `scripts/sync_metrics.py` if refreshing canonical numbers.
- [x] `python3 case-studies/booking-ledger-rescue/run_case_study.py` -> exit `0` (asserts honest `NOT_YET`, unsigned).
- [x] Local HTTP serve check on `docs/` (automated in `test_skills_valid.py`): zero `../` escapes, mirrored `docs/assets/`, all assets/links HTTP 200.
- [x] Temp-HOME install smoke test: `HOME=/tmp/dre-home ./install.sh --copy` and `--uninstall --force` (done 2026-12-27: 9 SKILL.md installed, 0 after uninstall; `install.ps1` still Windows-CI-only, not run on real Windows).
- [x] Quickstart smoke test on both Python (incl. relative imports) and JS/TS (incl. nested dirs) fixtures.
- [x] Community files present: `SECURITY.md`, `CODE_OF_CONDUCT.md`, `CHANGELOG.md`, `ROADMAP.md`, `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`.
- [ ] Spot-check skill loading in at least one target agent (Claude Code, Codex, or another `SKILL.md` consumer).

## 5. Release Hygiene
- [ ] Initialize a clean git repository (`git init`) and inspect `git status` / `git diff --cached`.
- [ ] Tag `v3.0.0` once pushed.
- [ ] Publish GitHub Release with the note draft below.

---

## Launch Copy Drafts (Honest, Zero Hype — Review Before Posting)

### Hacker News — `Show HN`
- **Title:** `Show HN: dre-skills – Rescue messy code with agents (we rescued our own 2,326-line CLI)`
- **Body:**
  > LLMs make shipping patches cheap, so prototypes turn into untouchable piles of undocumented `if` statements. Classic big-bang rewrites break hidden rules; small in-place refactors leave the patch pile intact.
  >
  > `dre-skills` is a zero-dependency bundle of three portable `SKILL.md` skills (`dre`, `dre-harvest`, `dre-verify`) + a stdlib Python 3.10+ CLI wrapped in an **anti-gaming verification harness for coding agents**:
  > - **Knowledge ledger (`K-xxx`)** before touching code, separating bugs from features
  > - **Locked oracle + executed subprocess negative control** (free-text notes and `starter_smoke` syntax checks fail `proof`)
  > - **Python AST + JS/TS ESM/CJS/dynamic `import()` firewall** (plus tested Go/Rust/Java `re:` recipes; honestly documented as static analysis, not a sandbox)
  > - **Hardened `audit-commands --strict`** (flags `python3 -c`, `node -e`, network/file-write one-liners, `shell: true`) and **per-check `exit=0` rerun-log block binding**
  >
  > To avoid hand-waving, it ships **four** runnable suites (all numbers synced from committed artifacts via `scripts/sync_metrics.py --check`):
  > 1. **Self-rescue of our own 2,326-line `dre.py` monolith** (committed `before/` snapshot, 19-case diff, `max_file 2326→701`, `max_fn 230→122`, `branches 87→44`, honest `+58.5%` total LOC, local 5-sample startup `R=0.928` -> `STANDARD_PASS`).
  > 2. **3-domain × 3-seed deterministic ablation** (`billing`, `shipping`, `inventory`; `12/12` happy-path pass on both; naive ships `20/20` regressions across `212/262` grid and `345/450` seeded cases; DRE ships `0/20`).
  > 3. **Pricing mechanism demo** (`strictly_better`, explicitly caveated as removing accidental JSON deep-cloning).
  > 4. **6-file booking case study** (6/6 bugs fixed, 0 unexplained diffs, yet LOC `+145.7%` and latency `3.107x` slower -> honest **`NOT_YET`**, `verify` refuses to sign).
  >
  > Prior art: Strangler Fig (Fowler), Characterization Tests (Feathers), Differential Testing (McKeeman), Mikado Method. MIT licensed, zero deps.

### X / Twitter Thread Draft
1. We built a skill pack to stop coding agents from botching legacy rewrites — then ran it on our own 2,326-line CLI monolith.
   `max_file 2326→701` (`-69.9%`)
   `max_fn 230→122` (`-47.0%`)
   `max_branches 87→44` (`-49.4%`)
   `12/12` contracts preserved, `0` unexplained diffs.
2. Honest trade-offs (we refuse to hide them): total LOC grew `+58.5%` (JS/TS + runnable starter + `doctor`/`next` + hardening). We also ship a 6-bug booking rescue that honestly exits `NOT_YET` (`LOC +145.7%`, `3.107x` slower) so `verify` refuses to sign it.
3. Why happy-path tests lie: across 3 deterministic domains × 3 seeds (`billing`, `shipping`, `inventory`), naive clean rewrites pass `12/12` happy-path tests yet ship `20/20` hidden-rule regressions (`212/262` grid, `345/450` seeded). DRE ships `0/20`.
4. Anti-gaming isn't honor-system: `shell=False` by default, `audit-commands --strict`, Python AST + JS/TS import firewall, no `.git` in verifier packets, semantic negative controls, and per-check `exit=0` rerun-log block binding. MIT, zero deps.

### Reddit Draft (`r/ExperiencedDevs` / `r/ClaudeAI`)
> Built `dre-skills` (MIT, zero deps, Python 3.10+ stdlib, Claude Code + Codex + generic `SKILL.md`) for replacing messy/vibe-coded modules without big-bang regressions or fake agent proofs. It ships **four** runnable suites synced to committed artifacts: a committed self-rescue of its own 2,326-line `dre.py` monolith (`max_file 2326→701`, honest `+58.5%` total LOC, signed `STANDARD_PASS`), a 3-domain × 3-seed deterministic ablation (`20/20` naive hidden-rule regressions caught), a pricing mechanism demo, and a booking case study that deliberately ships as an honest `NOT_YET` (`LOC +145.7%`, `3.107x` slower -> verifier refuses to sign). Curious where people hit the sharpest edges trying it on real repos.

### GitHub Release Note Draft (`v3.0.0`)
- Flagship self-rescue case study (`case-studies/dre-cli-rescue/`): rescued 2,326-line `dre.py` into modular `dre_cli/` package with committed `before/` snapshot and signed `STANDARD_PASS` proof.
- Multi-fixture, multi-seed ablation (`case-studies/naive-vs-dre-ablation/`): 3 domains × 3 RNG seeds, zero API keys, honest LOC comparison.
- Single-source-of-truth metric sync (`scripts/sync_metrics.py --check`) covering all docs, SVGs, and `docs/assets/`.
- Zero-cliff `quickstart`: generates immediately runnable Python (relative-import aware) or JS/TS (recursive, `.ts` runner detection; `.tsx` detection/guidance only) starter harnesses under `.dre/starter/`.
- Harder anti-gaming verification & safety: tier-aware proofs, semantic negative-control gate, per-check `exit=0` rerun-log block binding, and `audit-commands --strict` flagging inline/network/file-write one-liners.
- Practicality & shareability: `doctor`/`next`, teaching errors, animated terminal SVG, local badges, and zero-CDN `docs/` landing page.

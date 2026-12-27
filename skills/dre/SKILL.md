---
name: dre
description: Destruct and Reconstruct Engineering (DRE) for rescuing messy or vibe-coded codebases without big-bang rewrite regressions. Use when asked to rewrite, rebuild, replace, or cleanly rescue a tangled module, subsystem, or legacy core; extract patch knowledge before replacing code; run differential parity tests; or prove a rewrite is safer, cleaner, faster, or easier to extend.
license: MIT
compatibility: Requires Python 3.10+ (stdlib only); git recommended for branch/worktree isolation.
metadata:
  version: "3.0.0"
  scope: "full-core,partial,cbse"
  rigor: "lite,standard,strict"
---

# DRE — Destruct and Reconstruct Engineering

> The old system is a **witness**, not a blueprint. Patches are **knowledge**, not trash.
> Never destruct a core before locking a falsifiable oracle.

Use this unified workflow whenever you need to replace messy, patch-heavy, or vibe-coded code instead of piling on another patch or doing an unverified big-bang rewrite.

**What is new here vs classic prior art:** Strangler Fig (Fowler), Characterization Testing (Feathers), Differential Testing (McKeeman), and the Mikado Method are classic foundations. `dre-skills` wraps them in an **anti-gaming verification harness for coding agents** — blocking prose-only negative controls, unedited `starter_smoke` checks, `importlib`/ESM/CJS shortcut-wrappers around old code, stuffed/missing-exit rerun logs, and self-certification, while treating `NOT_YET` as a first-class refusal verdict.

## 1. Choose Your Mode and Rigor First

Do not apply heavy ceremony to a 100-line module, and do not skip safety gates on a stateful service. Pick one **mode** and one **rigor tier**, then announce both to the user before editing code.

| Mode | When to choose it | Key guardrails |
|---|---|---|
| **full-core** | Replacing a bounded domain core (pricing, parser, rules engine, CLI logic, state machine). | Archive old core, rebuild at a new path, hard import firewall, differential parity. |
| **partial** *(conceptual-ancestor)* | Repo is too big or tangled to replace at once; only one subsystem or hot seam is in scope. | Strict blast-radius allowlist, read-only boundary around untouched code, seam adapter + contract tests, stop if edits leak. |
| **cbse** *(clean-room spec extraction)* | Post-core features with messy logic and few specs; you want observable behavioral specs before rebuilding. | Frozen snapshot, no git history/PR rationale during extraction, traceability matrix, human reviews gaps only. **Not a firewall** — cannot replace oracle + ledger. |

| Rigor | Best for | Required gates |
|---|---|---|
| **lite** | Single messy module, script, or afternoon rescue (60-second start). | Branch/worktree + archive + quick `K-xxx` notes + locked oracle w/ negative control + firewall + differential check + fresh-context spot check. |
| **standard** | Multi-module service, API, library, or team PR. | Lite + structured JSONL ledger (`E0–E3`), human decision queue for behavior changes/drops, rollback rehearsal, multi-metric structure check, extension drill. |
| **strict** | Stateful, high-risk, performance-critical, or production cutover. | Standard + pre-registered interleaved benchmark (bootstrap 95% CI), SHA256-sealed proof bundle, independent clean-copy verifier rerun + signed `verifier.json`, staged cutover & observation window. |

Read only the reference you need right now:
- Mode details, partial blast-radius rules, and CBSE workflow: [references/modes.md](references/modes.md)
- Tier ladder, gates, stop conditions, and when to abandon: [references/rigor-tiers.md](references/rigor-tiers.md)
- Isolation, archive-before-destruct, rollback, and oracle rules: [references/safety-and-oracles.md](references/safety-and-oracles.md)
- Non-honor-system fresh-context verification & proof bundles: [references/verification.md](references/verification.md)
- Language/stack adapters (Web/API, CLI, Library, UI, Data, ML/LLM, Infra): [references/profiles.md](references/profiles.md)

## 2. Non-Negotiable Safety Rules

1. **Isolate first.** Work in a dedicated git branch or worktree — never directly on `main`/`master` or production.
2. **Never destruct without a locked oracle.** Write characterization / golden / invariant tests at the public seam and run a **negative control** (deliberately break one rule and confirm the oracle fails).
3. **Archive before destruct.** Snapshot old code (read-only tar.gz + SHA256) before deleting or isolating it. Do not destroy the only copy of original behavior.
4. **Do not translate; reconstruct.** Build the new core at a separate path from the extracted knowledge ledger, invariants, and quality goals. Put a firewall check in place so the new core cannot import or call the old core.
5. **No silent behavior changes.** Ambiguous edge behavior defaults to `preserve`. Fixes, strictening, or drops require explicit approval (or clearly labeled `intentional-change` in Lite mode).
6. **Never edit the oracle or move thresholds to turn red into green.** Fix the new core, or record an approved oracle bug / threshold revision with old evidence intact.
7. **Stop on three strikes.** If the same gate or blocker fails three times in a row, stop guessing, diagnose the root cause (wrong seam, ambiguous rule, oversized scope, untestable behavior), and report options. Abandoning a rewrite and keeping the old system is a legitimate professional outcome.
8. **No self-certification.** The builder never signs off on its own proof. Use `dre-verify` (or a separate fresh-context session/reviewer) against a clean packed copy.
9. **No private data or secrets.** Never copy tokens, credentials, or PII into ledgers, fixtures, logs, or proof bundles.
10. **Report honestly.** If evidence is flat, slower, inconclusive, or incomplete, say `NOT_YET`. Never claim `strictly_better` without passing evidence across every required dimension.

## 3. Unified Workflow

Run the optional zero-dependency helper `scripts/dre.py` (relative to this skill directory) to mechanize checks.

### Step 0 — Bound & Isolate
- Define: `old_paths`, `new_paths` (non-overlapping), public `seams`, `mode`, `rigor`, and non-goals.
- For **partial** mode, write an explicit `blast_radius` allowlist before touching a single file.
- Verify git branch/worktree isolation: `git checkout -b dre/<target>` (or `git worktree add`).
- Optional 60-second scan + runnable lite starter harness (Python or JS/TS; executes immediately; proof still requires your real CUSTOM_CASES, marked `"starter": true` so `proof` will not rubber-stamp unedited checks):
  `python3 <skill-dir>/scripts/dre.py quickstart <old_path>`
  (Stuck on what to run next? Run `python3 <skill-dir>/scripts/dre.py doctor` or `dre.py next` for a single next command. Explicit init: `python3 <skill-dir>/scripts/dre.py init --name <name> --tier lite|standard|strict --mode full-core|partial|cbse --old-core <old> --new-core <new> --operator <op> --verifier <ver> --builder <builder>`.)

### Step 1 — Harvest Patch Knowledge (Read-Only)
- Use the companion `dre-harvest` skill for thorough extraction or CBSE specs.
- Quick scan: `python3 <skill-dir>/scripts/dre.py scan <old_path>` surfaces `TODO/FIXME/HACK/XXX/WORKAROUND` markers and git history clues.
- Record each patch/edge behavior as an observable proposition (`K-001`, ...), not a line-by-line paraphrase. Default uncertain behavior to `preserve`.
- Send only **value/intent/risk** questions to the human — never ask what you can check in code or tests.

### Step 2 — Lock the Oracle & Baseline
- Pin public seams with characterization/golden/error/invariant tests that run against *both* `old` and `new`.
- Control nondeterminism (clock, seed, RNG, timezone, ordering, network). Never mask whole outputs.
- Verify `baseline_old` passes consistently (no flaky tests; repeat >= 3x for Standard/Strict).
- Configure and run `negative_control` (`dre.py run negative_control`): mutate the code in a temp copy, invoke the real oracle subprocess, and emit a final JSON line proving `mutation_detected: true`, `baseline_exit_code: 0`, `mutated_exit_code != 0`, and `oracle_command`. Free-text notes alone fail `dre.py proof`.

### Step 3 — Archive, Firewall & Rollback
- Archive old code: `python3 <skill-dir>/scripts/dre.py archive`.
- Configure `forbidden_patterns` blocking imports/calls/paths from `old_paths`.
- Document rollback trigger + revert step (rehearse for Standard/Strict).
- For Strict tier, **pre-register** `benchmark.json`, `structure.json`, and `extension.json` *before* writing new code.

### Step 4 — Reconstruct Cleanly Behind the Firewall
- Build at `new_paths` from the ledger + invariants. Keep domain logic pure and separate from I/O adapters.
- Start with a thin walking skeleton through the real seam, then implement high-risk `K-xxx` items first.
- Add no unrequested features. Apply the Rule of Two before inventing abstractions.
- Configure argv-list commands (`shell=False` by default; string commands are rejected unless `"shell": true` AND `--allow-shell`). Run `dre.py audit-commands --strict` before running unfamiliar configs (flags `python3 -c`, `node -e`, network & file-write one-liners).
- Run: `python3 <skill-dir>/scripts/dre.py firewall` (Python AST + JS/TS ESM/CJS/dynamic `import()` + pattern check; *not* a runtime sandbox) and `baseline_new`.

### Step 5 — Differential Check & Evidence
- Run identical inputs through `old` and `new` and compare outputs *and* errors. Classify every diff: `equivalent-normalized`, `approved-change`, `regression`, `oracle-bug`, or `unknown` (blocks progress).
- Measure what your tier requires (structure metrics, interleaved benchmark with correctness checksum, extension drill on a real unimplemented change).
- Seal tier-aware proof (`lite_pass` / `standard_pass` / `strictly_better` / `not_yet`): `python3 <skill-dir>/scripts/dre.py proof` seals `.dre/proof.json` with SHA256 hashes of every evidence file and `bundle_sha256`.

### Step 6 — Independent Fresh-Context Verification
- Pack a clean-room verifier packet (no builder chat history, narration, or `.git`; preserves `blast-radius` via SHA256 snapshot):
  `python3 <skill-dir>/scripts/dre.py pack-verifier --out <tmp-dir>`
- Hand `<tmp-dir>` to a fresh session/subagent/human using the `dre-verify` skill.
- Verifier audits `VERIFIER_TASK.md` commands BEFORE running them, reruns checks in that clean copy (including `firewall` and `blast-radius` in partial mode), audits hashes, negative control, and sampled `K-xxx` mappings, then signs:
  `python3 <skill-dir>/scripts/dre.py verify --by <verifier> --method "<what was actually rerun>" --confirm-independent [--rerun-log <log>]`
- Run `python3 <skill-dir>/scripts/dre.py check-proof` to confirm freshness and signature match.

### Step 7 — Cutover or Stop Cleanly
- Lite/Partial: open PR with before/after evidence — paste `python3 <skill-dir>/scripts/dre.py card` output (verdict, blockers, bundle hash) into the PR description — keep old snapshot/archive tag until merged and verified.
- Strict: canary/staged rollout, observe real metrics for the agreed window, verify stop conditions stayed clear, disable old runtime paths/flags, keep read-only archive sealed.
- Record lessons learned (including what got *slower*, stayed *flat*, or remained *unverified*).

## 4. Reporting Format

Always report status using this concise structure:

```markdown
## DRE Status
- Target / mode / rigor:
- Isolation & archive: branch/worktree | archive path + sha256
- Oracle & negative control: command -> exit code | mutation detected?
- Firewall & differential: hits | matched / total | unexplained diffs
- Measurements (report flat/slower honestly): speed | structure | extension drill
- Proof & verifier: bundle_sha256 | signed by (fresh context?) | freshness check
- Verdict: PASS / NOT_YET / ABANDONED
- Blockers & unverified gaps:
- Next step:
```

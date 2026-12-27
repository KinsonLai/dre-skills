# Verifier Anti-Gaming Checklist

Check every applicable item during a clean-copy rerun. Any red flag is a blocker — reject rather than fix.

## 1. Integrity & Independence
- [ ] Verifier is not the builder and not the operator.
- [ ] Verifier ran in a fresh context with no builder narration or patch history influencing judgment.
- [ ] `bundle_sha256` recomputes cleanly; every file in `proof.json.evidence[]` exists with matching SHA256 and byte count.
- [ ] Archive tar.gz exists and matches `archive.json` SHA256.
- [ ] No evidence of post-result threshold edits in `benchmark.json` / `structure.json` / `extension.json` (or revision is disclosed and approved).

## 2. Oracle & Behavior
- [ ] `baseline_old`, `baseline_new`, and `differential` all exited `0` on rerun.
- [ ] `audit-commands` reviewed BEFORE executing any command in the clean copy (reject unreviewed `shell: true`, network fetches, secret reads, or path escapes).
- [ ] `negative_control` invoked the real oracle subprocess (not a free-text note) and observed `baseline_exit_code=0`, `mutated_exit_code!=0`.
- [ ] Oracle tests the public seam, not mirrored private helpers.
- [ ] No skipped tests, empty pass commands, or broadened output normalization hiding real diffs.
- [ ] Every `intentional-change`, `drop`, or `preserve-stricter` has rationale + approval. No expired waivers.
- [ ] Partial mode: `blast-radius` passes inside the clean packet (via `.dre/blast-radius-snapshot.json`, no `.git` required) confirming edits stayed inside `allowed_paths`.

## 3. Firewall & Cleanliness
- [ ] `firewall` scan reports zero hits on `new_paths` (AST + pattern check catches aliases, `importlib`/`__import__`/`runpy`/`sys.modules`, `exec`/`eval`; remember static analysis is *not* a runtime sandbox — inspect manually for reflection or subprocesses).
- [ ] Patterns were not weakened to hide a real dependency.
- [ ] Structure metrics apply the exact same counting/exclusion rules to `old` and `new`.
- [ ] No minification, one-lining, comment stripping, or moving logic into `generated/`/`vendor/` to game LOC.
- [ ] **Explanation-burden check:** Pick one core flow and trace a `K-xxx` rule from code + ledger alone without asking the builder.

## 4. Benchmark Fairness (when speed is claimed)
- [ ] Correctness checksum/contract validated *before* timing in both old and new.
- [ ] Same machine, runtime, flags, and representative input workload.
- [ ] No sleeps/debug builds/throttling in old; no hardcoded inputs, unverified caches, or untimed background work in new.
- [ ] Raw samples present, randomized interleaving used, bootstrap 95% CI upper bound `< 1.0` for every `faster` primary metric.
- [ ] No metric regressed beyond `max_regression` (and `inconclusive` is NOT reported as `faster`).

## 5. Extension Drill Fairness (when required)
- [ ] Drill is a real, unimplemented change (not reverse-engineered to flatter the new design).
- [ ] Same brief and timebox applied to isolated old/new spikes; spikes were not merged into core.
- [ ] All five cost fields (`files_touched`, `modules_touched`, `core_files_touched`, `public_changes`, `loc_changed`) match the actual diffs.
- [ ] No cost field increased; at least one strictly decreased.

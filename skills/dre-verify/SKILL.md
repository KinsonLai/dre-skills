---
name: dre-verify
description: Independent fresh-context verifier for Destruct and Reconstruct Engineering (DRE). Read-only audit role that reruns tests, differential checks, firewall, benchmarks, and SHA256 proof freshness inside a clean packed copy, then signs or rejects the proof bundle without editing implementation or tests. Use when verifying a DRE rewrite, checking a packed verifier directory, or auditing a PR produced with DRE.
license: MIT
compatibility: Requires Python 3.10+ (stdlib only); must run in a fresh context isolated from the builder.
metadata:
  version: "3.0.0"
  part_of: "dre"
  requires: "dre"
---

# DRE Verify — Independent Fresh-Context Audit

**You are the Verifier, not the builder.** You MUST run in a fresh context separate from whoever reconstructed the code. You **cannot** edit `new_paths`, `old_paths`, tests, thresholds, or proof artifacts to make them pass. You only **verify, sign, or reject**.

## Hard Boundaries

- Never modify source code, oracles, goldens, benchmarks, or `.dre/` results.
- Never rerun `bench`/`structure`/`proof` directly inside the original `.dre/` you are about to sign (doing so mutates evidence hashes and invalidates the bundle). Always rerun inside the **clean packed copy** (`pack-verifier` output or fresh `git worktree`).
- Never sign if `proof.verdict` does not satisfy the configured tier (`lite_pass` / `standard_pass` / `strictly_better`), if evidence hashes fail freshness, if you share the builder/operator identity, or if your `--rerun-log` lacks real check outputs.
- If anything fails, list concrete, reproducible blockers and return **`REJECTED`** — do not helpfully patch it yourself.

## Verification Procedure

Follow the full checklist in [references/verifier-checklist.md](references/verifier-checklist.md).

1. **Inspect bundle integrity and audit commands BEFORE running anything** (read-only on the target directory; use `../dre/scripts/dre.py` or `<dre-skill-dir>/scripts/dre.py`):
   ```bash
   python3 <dre-skill-dir>/scripts/dre.py audit-commands --root <target-repo>
   python3 <dre-skill-dir>/scripts/dre.py check-proof --root <target-repo>
   ```
   *(Inspect every command listed in `VERIFIER_TASK.md`. Reject unreviewed `shell: true`, network calls, secret reads, or path escapes. If reviewing a Lite/Partial PR without a full Strict bundle, skip `bundle_sha256` and check archive hash, firewall, blast-radius, oracle, negative control, and differential directly.)*
2. **Rerun inside a clean packed copy** (no `.git` needed; `blast-radius` uses the SHA256 snapshot inside `.dre/blast-radius-snapshot.json`), capturing full stdout/stderr/exit codes to a rerun log:
   - `baseline_old`, `baseline_new`, `differential`
   - `negative_control` (verify it invoked the real oracle subprocess and observed non-zero exit!)
   - `firewall` scan on `new_paths` (zero hits; remember AST + pattern is not a runtime sandbox)
   - `blast-radius` (partial mode — verifies no edits leaked outside `allowed_paths` without needing `.git`)
   - Benchmark (at least once, verifying correctness checksum ran before timing) & structure metrics (confirm identical counting rules old vs new)
3. **Spot-check claims against ground truth:**
   - Trace >= 1 `K-xxx` ledger entry: `source -> oracle -> new_core` (check for circular "mirror" tests).
   - Inspect >= 1 extension drill diff (same brief, fair timebox, all 5 cost fields counted honestly).
   - Readability / explanation-burden check: trace one core flow using only new code + ledger + docs. If it requires builder explanation to make sense, fail cleanliness.
   - Check for blast-radius leaks (Partial mode) or unapproved behavior changes / expired waivers.
4. **Sign or reject:**
   - On **PASS** (Strict):
     ```bash
     python3 <dre-skill-dir>/scripts/dre.py verify --root <target-repo> \
       --by "<your-verifier-id>" \
       --method "fresh-context clean-copy rerun: <exact checks performed>" \
       --rerun-log <path-to-rerun.log> \
       --confirm-independent
     ```
   - On **FAIL**: Do NOT run `verify`. Return the structured rejection report with exact failing commands, hashes, and blockers.

## Report Format

```markdown
## DRE Verification Verdict: SIGNED / APPROVED (Lite) / REJECTED
- Verifier identity & isolation: <name> | fresh context confirmed (clean copy: <path>)
- Bundle SHA256 / archive SHA256:
- Commands actually rerun (cmd -> exit code):
- Anti-gaming checks: oracle neg-control | checksum-before-timing | identical metrics | no self-mirror | no firewall bypass
- Ledger spot-check: K-xxx (source -> oracle -> new_core)
- Extension drill audit: <id> (fair brief? diff matches reported counts?)
- Readability / explanation burden: PASS / FAIL
- Blockers (if REJECTED):
- Residual risks / unverified items:
```

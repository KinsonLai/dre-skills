# Progressive Rigor Tiers, Gates, and Stop Conditions

All three tiers share the same core safety rules: **branch/worktree isolation, locked oracle with negative control, archive before destruct, firewall, no silent changes, and independent verification.** Rigor adjusts ceremony, sample sizes, and enforcement — not honesty.

## Tier Comparison

| Aspect | Lite | Standard | Strict |
|---|---|---|---|
| **Typical target** | Single module, script, helper, small CLI | Multi-module service, API, library, frontend core | Stateful, high-risk, perf-sensitive, or production cutover |
| **Time horizon** | Minutes to half a day | Days | Days to weeks |
| **Knowledge ledger** | Short bulleted `K-xxx` notes (or JSONL) | Full `ledger.jsonl` with `E0–E3` evidence & dispositions | Full `ledger.jsonl`, all `preserve` at `E3` (or expiring waiver) |
| **Oracle & flaky check** | Golden + edge/error tests + 1 negative control | Same + 3x rerun (0 flaky) + nondeterminism log | Same + contract/security/migration oracles as applicable |
| **Archive & rollback** | `dre.py archive` + git branch revert | Archive + written `rollback.json` (rehearsed) | Archive sealed + rehearsed rollback + backup check |
| **Benchmark** | Optional (skip if speed is not claimed) | Recommended if claiming speed (>= 9 samples) | Mandatory if claiming `strictly_better` (interleaved, checksum, bootstrap 95% CI, >= 9 samples S / 15 M / 25 L) |
| **Structure metrics** | Optional quick LOC/complexity diff | At least 2 primary metrics (same rule old/new) | At least 2 primary improved + no regression + readability/explanation-burden audit |
| **Extension drill** | Optional | 1 real unimplemented backlog change | 1–3 drills, cost vector non-increasing & >= 1 strictly lower, verified by verifier |
| **Fresh-context verifier** | Separate session/reviewer spot-checks diff, oracle, firewall, negative control | Clean-copy rerun of oracle + differential + firewall + sampled `K-xxx` | Full `pack-verifier` clean-copy rerun + SHA256 freshness + `--rerun-log` + signed `verifier.json` bound to `bundle_sha256` |
| **Cutover** | PR + keep archive tag | Flag / staged PR + smoke observation | Canary / shadow / blue-green + observation window + stop triggers + old runtime disabled |

## When Speed or LOC Are Neutral

You do **not** have to force a false `strictly_better` claim:
- **Valid Lite/Standard outcome:** *"Behavioral parity proven (0 diffs), extension cost dropped 6→2 touchpoints, LOC flat, latency ~10% slower (microsecond scale). Approved as maintainability trade-off."*
- **Strict outcome:** If any required dimension fails or is `inconclusive`, verdict is **`NOT_YET`** — never relabel `inconclusive` as `faster`, and never lower thresholds after seeing results.

## Pre-Registration Rule (Standard/Strict)

Lock before writing `new_paths`:
- Workload, metrics, direction (`lower` / `higher`), `min_improvement`, `max_regression`, `samples`, `warmups`, `seed`.
- Structure metric definitions and exclusions (never minify or hide code in generated/vendor folders).
- Extension drill brief, timebox, and cost fields (`files_touched`, `modules_touched`, `core_files_touched`, `public_changes`, `loc_changed`).

If a plan genuinely had a bug (e.g., broken path or unrepresentative workload), record the old plan, reason, timestamp, and approver, and disclose the revision in the final report.

## Three-Strike Stop Rule

If the **same gate or blocker fails three consecutive times**, stop editing code and run a root-cause check:
1. **Bad oracle?** Fix only with preserved old evidence + explanation + approval.
2. **Fuzzy ledger statement?** Rewrite `K-xxx` into an observable condition → result.
3. **Oversized scope?** Shrink to **partial** mode and rescue one slice first.
4. **Wrong architecture?** Restart reconstruction on a clean branch while keeping the ledger & oracle.
5. **Untestable behavior?** Escalate for sanitized fixture, waiver with expiry, or stop.
6. **Budget exhausted?** Deliver `NOT_YET` with artifacts and concrete next steps.

## When Abandoning Is the Right Call

Stop and keep the old system (preserving your harvested ledger and oracle as reusable assets) when:
- Old core cannot be isolated safely, and building a seam costs more than the rewrite saves.
- Production-like data or a reliable oracle cannot be obtained for critical behavior.
- Reconstructed core cannot justify its cost on the agreed dimensions within budget.
- Maintenance pain is lower than replacement risk.
- Regulatory/security sign-off is missing.

## Proof Truth Table (Strict Tier)

| Dimension | Required? | Failure effect |
|---|---|---|
| Behavior parity + ledger closure + no unexplained diffs | Hard yes | `NOT_YET` |
| Speed: no metric `worse`; >= `min_improved_primary` `faster` (point + 95% CI upper < 1.0) | Hard yes (when enabled) | `NOT_YET` |
| Structure: no metric `worse`; >= `min_improved_primary` `improved`; readability check passes | Hard yes | `NOT_YET` |
| Extension: >= `min_drills`; all 5 cost fields `<= old`, >= 1 strictly `< old` | Hard yes | `NOT_YET` |
| Fresh-context signed `bundle_sha256` with fresh evidence hashes | Hard yes | `NOT_YET` |

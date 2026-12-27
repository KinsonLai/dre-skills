# Clean-Room Behavioral Spec Extraction (CBSE) Checklist

CBSE extracts externally observable behavioral specs from a **frozen codebase snapshot + oracle**, not pure requirements from thin air. Treat it honestly: distilled specs can carry old structural assumptions, so CBSE is **not** a firewall and **never** replaces the oracle or ledger.

## Input Rules

- **Snapshot locked:** No edits to target code while extracting.
- **Allowed:** Frozen source snapshot, oracle/test cases, user intent evidence (issues, tickets, acceptance criteria — labeled with provenance), feature ID list.
- **Excluded during extraction:** Git history, PR comments, commit rationales, author explanations (prevents cargo-culting patch excuses into requirements).
- **Ideal rigor:** 2–3 independent fresh-context extractors for Standard/Strict; diff their outputs rather than averaging.

## Entry Format

For each requirement entry, record:
- `id`, `feature`, `observable_behavior`
- `preconditions`, `postconditions`, `state_transitions`
- `edges_errors_ux` (ordering, defaults, exact formatting, error semantics)
- `non_functional` (perf, security, compatibility, platform)
- `non_goals`
- `provenance`: `oracle:<id>` | `intent:<ref>` | `code_inferred`
- `confidence` (`high` | `medium` | `low`) and `open_questions`

**Do NOT include** internal class/module/function/data-structure names, algorithms, library picks, or internal API shapes (except externally observable formats, protocols, or CLI flags).

## Required Sections

1. **Behavioral requirements** (observable only)
2. **Cross-feature interactions** (separate section — e.g., booking window vs write action, cancel vs refund, auth gate vs read fallback)
3. **Bug fixes** (convert into regression tests, tracked separately from features)
4. **Dead code / debug / incidental list** (never promoted into requirements)
5. **Traceability matrix** (`oracle/ledger ID` ↔ `spec ID` ↔ `test ID` or `GAP`)
6. **UNVERIFIED gaps** (explicitly retained, never quietly filled)

## Gates & Stop Conditions

- **Traceability:** Silent drop = fail.
- **Extractor diff:** Conflicts become open questions for human gap review — no silent majority vote.
- **Pilot first:** Validate one feature end-to-end (plus ablation if affordable: old code vs distilled spec vs oracle+ledger) before scaling.
- **Feature–core boundary:** Define explicit ports/contract tests between features and core.
- **Stop and revert to ledger + oracle** if: oracle coverage is thin with no owner to fill it, no feature–core contract exists, codebase exceeds chunked cross-cutting visibility, no human owner will sign off gaps, or no pilot metrics/budget exist.

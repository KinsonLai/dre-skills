# DRE Modes: Full-Core, Partial, and CBSE

Pick one mode at Step 0 based on coupling, blast radius, and whether you own the whole core.

## 1. Full-Core DRE

Use when a domain core is small or well-bounded enough to replace completely (e.g., pricing calculator, rule engine, parser, scheduler, CLI transform, standalone library).

- **Boundary:** Separate domain logic (`old_paths`) from framework wiring, HTTP/CLI adapters, UI, vendor, and generated code.
- **New path:** Rebuild in non-overlapping `new_paths`.
- **Firewall:** Hard block on importing, calling, inheriting, or dynamically loading anything from `old_paths`.
- **Parity:** Run the same seam oracle and differential harness against both `old` and `new`.
- **Exit:** Old core removed from runtime/build; kept only as read-only archive/oracle until cutover window closes.

## 2. Partial / Conceptual-Ancestor DRE

Use when the repository is too big, messy, or actively developed to replace the entire core — or when you only need to rescue one hotspot while leaving the rest intact.

Instead of pretending to rebuild the whole system, you replace **one slice** or extract a **conceptual ancestor** (the minimal clean domain contract hidden inside tangled code).

### Mandatory Blast-Radius Guardrails

Write these down *before* editing a single line:

1. **Allowlist (`allowed_paths`):** Exact files/directories you may edit (new slice + thin seam adapter + tests). Everything else is read-only.
2. **Untouched boundary:** Explicitly list neighbor modules, shared DB tables, routes, and globals that MUST NOT change.
3. **Seam pin:** Wrap or tap the exact entry point where traffic hits the slice. Lock characterization/contract tests on that seam *before* replacing internals.
4. **Adapter cap:** One thin compatibility shim at the seam is allowed during rollout. Track its removal condition and owner so it does not become permanent legacy code.
5. **Single writer:** Never let old and new slices both mutate the same state without reconciliation. Route each input deterministically to one writer.
6. **Instant revert unit:** Keep the change inside one reviewable PR, feature flag, or isolated worktree so rollback is a single revert.
7. **Stop / escalate trigger:** If a required change spills outside `allowed_paths`, alters an unowned DB schema, or breaks an untouched caller's contract, **STOP**. Do not quietly widen the refactor — either expand the charter with approval, carve a smaller seam, or revert.

### What Partial DRE Can and Cannot Claim

- Can claim: parity, bug findings, structure, speed, or extension gains **for the rescued slice only** (label measurements with exact scope).
- Cannot claim: whole-repo improvement, elimination of shared flaws outside the slice (e.g., routing, UI, templates, or upstream queries), or `strictly_better` for the entire application.

## 3. Clean-Room Behavioral Spec Extraction (CBSE)

Use for **post-core or patch-heavy features** where code is noisy and you want structured observable behavioral specs before rebuilding (e.g., booking flows, onboarding, approvals, admin ops).

### Crucial Honesty Caveat

CBSE is **NOT** a true clean-room firewall:
- Reverse-engineering behavior from existing code leaks implicit assumptions (data shapes, naming habits, workflow framing).
- Therefore CBSE **does NOT replace the oracle or ledger**.
- Accurate claim: *"The rebuild did not directly read the old implementation, though it was guided by a normalized behavioral summary extracted from it."*

### Input Layering

| Role | Allowed inputs | Forbidden inputs |
|---|---|---|
| **Spec Extractor** (fresh context; ideally 2–3 independent extractors for Standard/Strict) | Frozen codebase snapshot, oracle tests, user intent evidence (issues, acceptance criteria — marked with provenance), feature inventory IDs. | Git history, PR threads, commit rationales, author explanations. Code snapshot must stay frozen during extraction. |
| **Implementer** (fresh context) | Approved behavioral spec entries + oracle/new requirement tests + feature–core port contract. | Old feature implementation code. |

### Observable Spec Entry Rules

Every spec entry describes **externally observable behavior only**:
- ID, feature, observable behavior, preconditions/postconditions, state transitions.
- Edge cases, error/UX semantics, ordering, defaults, formatting.
- Non-functional constraints (perf, security, compatibility, platform).
- Explicit non-goals.
- Provenance (`oracle_test:<id>`, `intent:<ref>`, or `inferred_from_code`), confidence, and open questions.

**Forbidden in spec prose:** internal class/module/function/data-structure names, algorithm choices, library picks, internal API shapes (exception: externally observable formats, protocols, CLI flags).

Separate accounting:
- Put dead code, debug artifacts, and suspected incidental behavior in a separate list — do **not** promote them to requirements.
- Turn real bug fixes into **regression tests**, not just prose.
- Put **cross-feature interactions** in their own section (bugs routinely hide in interactions between features).

### CBSE Gates

1. **Traceability matrix:** Every oracle test and ledger feature maps to a spec entry; every spec entry maps to a test or is marked a `gap`. Silent drop = failure.
2. **Multi-extractor diff (Standard/Strict):** Record disagreements as open questions — never silently majority-vote.
3. **Human reviews gaps only:** Owner reviews gaps, contradictions, open questions, and final sign-off.
4. **Oracle first:** Lock old oracle + add tests for newly clarified requirements before rebuilding.
5. **Rebuild firewall:** Implementer gets specs + tests only. Check for copied old identifiers/structures as a soft signal.
6. **Feature–core contract:** Define explicit ports/contract tests between features and core — do not copy old core internals.
7. **Pilot first + ablation:** Try **one feature** before scaling. Where budget allows, compare (a) old code reference, (b) distilled spec, (c) oracle + ledger only against pre-registered metrics.

### CBSE Stop Conditions

Drop CBSE and fall back directly to ledger + oracle if any holds:
- Oracle coverage is too thin and nobody will fill it.
- No feature–core boundary contract exists.
- Codebase is too large for chunks to capture cross-cutting interactions.
- No human owner is available to sign off gaps.
- No pre-registered metrics or pilot scope exist.

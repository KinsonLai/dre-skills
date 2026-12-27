# Example 3 — Clean-Room Behavioral Spec Extraction (CBSE)

Use this for messy post-core features (booking flows, onboarding, approvals, admin ops) where you want observable behavioral specs before rebuilding — while staying honest that distilled specs can leak old structural assumptions.

## Rules in Practice

1. **Freeze the snapshot.** Do not edit feature code while extracting.
2. **Exclude git history and PR rationales.** Feed the fresh extractor only source snapshot + oracle tests + user intent evidence (labeled with provenance).
3. **Write observable entries only** — never internal function/table names:

```yaml
id: SPEC-BOOK-002
feature: booking-idempotency
observable_behavior: >
  If the same user retries booking creation for a slot they already hold
  in pending_confirmation or paid_declared status, return the existing booking ID
  instead of failing with "slot taken by another user".
preconditions: [authenticated account, active slot reference]
postconditions: [no duplicate booking created, original booking ID returned]
edges_errors_ux: [different user receives slot_unavailable conflict error]
provenance: intent:product-rule#idempotency (note: old code masked this branch behind availability check)
confidence: high
open_questions: []
```

4. **Track cross-feature interactions separately** (e.g., booking window checked on read vs write; cancel/expiry vs token/coupon refund).
5. **Turn bug fixes into regression tests**, not prose.
6. **Map traceability** (`oracle/ledger ID` <-> `SPEC ID` <-> `test ID` or `GAP`). Silent drop = fail.
7. **Stop if prerequisites fail** (thin oracle, no feature–core boundary contract, or no human owner to review gaps).

> **Important:** CBSE is *not* a firewall and does *not* replace the oracle or ledger. Pilot one feature first and compare metrics before scaling.

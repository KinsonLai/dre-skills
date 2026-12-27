# Ledger Schema (`K-xxx`) & Decision Queue

Each line in `.dre/ledger.jsonl` is one JSON object representing an observable proposition — never "keep as before".

```json
{
  "id": "K-001",
  "statement": "VIP orders receive free shipping even when taxable subtotal is below $50.00.",
  "kind": "business",
  "risk": "high",
  "evidence": "E3",
  "sources": ["code:legacy/pricing.py:42", "test:oracle.py::vip_free_shipping"],
  "disposition": "preserve",
  "status": "covered",
  "oracle": ["baseline_old", "differential"],
  "new_core": ["core/pricing.py:_shipping"],
  "owner": "maintainer",
  "notes": "Added after customer complaint; do not fold into general threshold."
}
```

## Field Rules

| Field | Allowed values / rules |
|---|---|
| `id` | Stable unique ID (`K-001`, ...); never reuse. |
| `statement` | Observable condition -> outcome. Must be falsifiable. |
| `kind` | `contract`, `data`, `security`, `reliability`, `performance`, `operational`, `business`, `accessibility`, `compatibility`, `accidental`, `obsolete`. |
| `risk` | `critical`, `high`, `medium`, `low` (`critical`/`high` require `owner`). |
| `evidence` | `E0` speculation · `E1` claimed in doc/commit, not reproduced · `E2` reproduced once/log/code+test · `E3` reproduced >= 2x including differential/contract against new core. |
| `sources` | Non-empty list of traceable references. |
| `disposition` | `pending` (only before demolition) · `preserve` · `preserve-stricter` · `intentional-change` · `drop`. |
| `status` | `open` · `covered` (requires `E3`, `oracle`, `new_core`) · `waived` (requires `approved_by`, `waiver_reason`, `expires`) · `approved-change` · `retired`. |
| `approved_by` + `reason` | Required for `preserve-stricter`, `intentional-change`, and `drop`. |

## Dispositions

- **`preserve`**: Keep observable behavior identical, including legacy quirks callers depend on.
- **`preserve-stricter`**: Keep intent, reject more invalid inputs (new contract; needs approval + new oracle).
- **`intentional-change`**: Fix a bug or drop obsolete behavior deliberately (needs approval + new oracle; shows as approved diff).
- **`drop`**: Remove dead/unneeded behavior (needs approval + evidence of no callers/traffic/contract).
- **`waived`** *(status)*: Temporarily accept an unproved risk with named approver, reason, and **expiration date**.

## Decision Queue (`.dre/decisions.jsonl`)

Put only **value, intent, and risk** questions here — never facts you can look up in code:

```json
{"id": "Q-001", "question": "Is O(n^2) item scanning part of the contract or accidental?", "default": "drop implementation detail; preserve output", "blocking": true, "status": "open", "owner": "operator"}
```

Blocking decisions must be answered before destructing or sealing proof.

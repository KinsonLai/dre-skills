#!/usr/bin/env python3
"""Standard 4-test happy-path suite — BOTH naive_rewrite and dre_rewrite pass 4/4."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def run_happy_path(fn) -> dict:
    checks = []

    def _check(name: str, ok: bool) -> None:
        checks.append({"name": name, "ok": ok})

    # 1. Basic standard renewal, on time
    r1 = fn({"plan": "standard", "seats": 5, "unit_price_cents": 1000})
    _check("basic_standard_renewal", r1["subtotal_cents"] == 5000 and r1["discount_cents"] == 0 and r1["late_fee_cents"] == 0)

    # 2. Volume discount clearly above threshold (12 seats > 10)
    r2 = fn({"plan": "standard", "seats": 12, "unit_price_cents": 1000})
    _check("volume_12_seats", r2["discount_cents"] == 1200)

    # 3. Unknown promo raises ValueError
    raised = False
    try:
        fn({"plan": "standard", "seats": 2, "unit_price_cents": 1000, "promo": "NOPE"})
    except ValueError:
        raised = True
    _check("unknown_promo_raises", raised)

    # 4. Clearly late renewal (day 10 > 3) charges 1500c late fee
    req4 = {"plan": "standard", "seats": 4, "unit_price_cents": 1000, "days_late": 10, "addons": [{"code": "SAML", "qty": 1, "price_cents": 500}]}
    snap4 = copy.deepcopy(req4)
    r4 = fn(req4)
    _check("late_renewal_with_addon", r4["late_fee_cents"] == 1500 and r4["subtotal_cents"] == 4500 and req4 == snap4)

    passed = sum(1 for c in checks if c["ok"])
    return {"total": len(checks), "passed": passed, "checks": checks}


if __name__ == "__main__":
    import json
    from legacy_billing import renew_invoice as legacy_fn
    from naive_rewrite import renew_invoice as naive_fn
    from dre_rewrite import renew_invoice as dre_fn
    print(json.dumps({
        "legacy": run_happy_path(legacy_fn),
        "naive": run_happy_path(naive_fn),
        "dre": run_happy_path(dre_fn),
    }, indent=2))

"""Happy-path tests shared by legacy, naive, and DRE shipping implementations."""
from __future__ import annotations


def run_happy_path(quote_fn) -> dict:
    checks = []

    r1 = quote_fn({"country": "US", "service": "ground", "weight_grams": 300, "subtotal_cents": 3000})
    checks.append(("domestic_small", r1["shipping_cents"] == 699 and not r1["free_shipping"]))

    r2 = quote_fn({"country": "US", "service": "ground", "weight_grams": 400, "subtotal_cents": 12000, "discount_cents": 1000})
    checks.append(("domestic_free_ship", r2["shipping_cents"] == 0 and r2["free_shipping"]))

    r3 = quote_fn({"country": "CA", "service": "ground", "weight_grams": 800, "subtotal_cents": 4000})
    checks.append(("intl_overweight", r3["shipping_cents"] == 1899))

    try:
        quote_fn({"country": "US", "service": "teleport", "weight_grams": 100, "subtotal_cents": 1000})
        checks.append(("invalid_service", False))
    except ValueError as exc:
        checks.append(("invalid_service", str(exc) == "unknown service"))

    passed = sum(1 for _name, ok in checks if ok)
    return {"passed": passed, "total": len(checks), "checks": checks}

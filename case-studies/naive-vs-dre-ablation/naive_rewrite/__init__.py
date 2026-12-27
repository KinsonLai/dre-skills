"""Plausible naive clean rewrite written from the high-level spec + happy-path tests.

Reads cleanly and passes 4/4 happy_path_tests.py — yet silently breaks 8 hidden
rules from legacy_billing/ because no K-xxx harvest or differential oracle ran.
"""
from __future__ import annotations

from dataclasses import dataclass

TAX_RATE = 0.0825
VOLUME_DISCOUNT = 0.10
LEGACY_PROMO_DISCOUNT = 0.20
LATE_FEE_CENTS = 1500
VALID_PLANS = {"standard", "enterprise"}
KNOWN_PROMOS = {"LEGACY20"}


@dataclass(frozen=True)
class AddonLine:
    code: str
    qty: int
    total_cents: int


def renew_invoice(req: dict) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")

    plan = req.get("plan", "standard")
    if plan not in VALID_PLANS:
        raise ValueError("unknown plan")

    seats = req.get("seats")
    if not isinstance(seats, int) or seats < 0:
        raise ValueError("invalid seats")

    unit_price = req.get("unit_price_cents")
    if not isinstance(unit_price, int) or unit_price < 0:
        raise ValueError("invalid unit_price_cents")

    days_in_period = req.get("days_in_period", 30)
    days_used = req.get("days_used", days_in_period)
    if (
        not isinstance(days_in_period, int)
        or not isinstance(days_used, int)
        or days_in_period <= 0
        or not (0 <= days_used <= days_in_period)
    ):
        raise ValueError("invalid period")

    days_late = req.get("days_late", 0)
    if not isinstance(days_late, int) or days_late < 0:
        raise ValueError("invalid days_late")

    promo = req.get("promo")
    if promo not in (None, "") and promo not in KNOWN_PROMOS:
        raise ValueError("unknown promo")

    # "Cleanly" merge duplicate addon codes for tidier invoice lines.
    merged: dict[str, list[int]] = {}
    for ad in req.get("addons") or []:
        code = ad.get("code")
        qty = ad.get("qty")
        price = ad.get("price_cents")
        if not isinstance(code, str) or not code or not isinstance(qty, int) or qty < 1 or not isinstance(price, int) or price < 0:
            raise ValueError("invalid addon")
        if code not in merged:
            merged[code] = [0, 0]
        merged[code][0] += qty
        merged[code][1] += qty * price

    addons = [AddonLine(code=c, qty=q, total_cents=t) for c, (q, t) in merged.items()]
    addon_total = sum(a.total_cents for a in addons)

    # Uses standard Python round() (banker's rounding) for proration & tax.
    prorated_base = round(seats * unit_price * (days_used / days_in_period))
    subtotal = prorated_base + addon_total

    discount = 0
    if seats > 10:
        discount += int(subtotal * VOLUME_DISCOUNT)
    if promo == "LEGACY20":
        discount += int((subtotal - discount) * LEGACY_PROMO_DISCOUNT)

    taxable = subtotal - discount
    tax = round(taxable * TAX_RATE)
    late_fee = LATE_FEE_CENTS if days_late >= 3 else 0

    return {
        "plan": plan,
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "tax_cents": tax,
        "late_fee_cents": late_fee,
        "total_cents": taxable + tax + late_fee,
        "addons": [{"code": a.code, "qty": a.qty, "total_cents": a.total_cents} for a in addons],
    }

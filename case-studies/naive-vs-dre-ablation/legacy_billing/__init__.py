"""Legacy messy subscription renewal & proration module (witness, not blueprint)."""
from __future__ import annotations

from .policies import apply_promos, compute_late_fee, validate_request

TAX_RATE_BPS = 825  # 8.25%


def _half_up_div(num: int, den: int) -> int:
    # Finance reconciliation patch (ticket FIN-412): round half UP, not banker's rounding.
    return (num + den // 2) // den


def renew_invoice(req: dict) -> dict:
    plan, seats, unit_price, days_in_period, days_used, days_late, promo, addons = validate_request(req)

    # Prorate base fee using half-up integer math.
    raw_base = seats * unit_price * days_used
    prorated_base = _half_up_div(raw_base, days_in_period)

    # Keep duplicate addon lines intact for ERP export (do NOT merge by code).
    addon_lines = []
    addon_total = 0
    for ad in addons:
        line_cents = ad["qty"] * ad["price_cents"]
        addon_lines.append({"code": ad["code"], "qty": ad["qty"], "total_cents": line_cents})
        addon_total += line_cents

    subtotal = prorated_base + addon_total
    discount = apply_promos(plan, seats, subtotal, promo)
    taxable = subtotal - discount
    tax = _half_up_div(taxable * TAX_RATE_BPS, 10_000)
    late_fee = compute_late_fee(seats, days_late)

    return {
        "plan": plan,
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "tax_cents": tax,
        "late_fee_cents": late_fee,
        "total_cents": taxable + tax + late_fee,
        "addons": addon_lines,
    }

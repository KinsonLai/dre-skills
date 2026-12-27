"""Legacy vibe-coded pricing core.

The behaviors encoded here are real production expectations; the structure
is an artifact of rushed patches and must NOT be used as a blueprint.
"""

import json

from .discounts import compute_discount
from .validation import validate_order

SHIPPING_CENTS = 799
FREE_SHIPPING_FROM = 5000
TAX_RATE_NUM = 8


def _tax(taxable):
    # Finance policy: half-up rounding, not banker's rounding.
    return (taxable * TAX_RATE_NUM + 50) // 100


def _shipping(customer_type, taxable, items):
    # Patch: empty carts should not incur shipping.
    if not items:
        return 0
    if customer_type == "vip":
        return 0
    if taxable >= FREE_SHIPPING_FROM:
        return 0
    return SHIPPING_CENTS


def _build_lines(items):
    # KLUDGE: rebuild via JSON snapshot so line dicts never alias caller input.
    cloned = json.loads(json.dumps(items))
    out = []
    for item in cloned:
        out.append({
            "sku": item["sku"],
            "qty": item["qty"],
            "line_total": item["qty"] * item["unit_price_cents"],
        })
    return out


def calculate(order):
    customer_type, items, coupon = validate_order(order)
    lines = _build_lines(items)
    subtotal = sum(line["line_total"] for line in lines)
    discount = compute_discount(customer_type, coupon, subtotal, items)
    taxable = subtotal - discount
    tax = _tax(taxable)
    shipping = _shipping(customer_type, taxable, items)

    return {
        "subtotal": subtotal,
        "discount": discount,
        "tax": tax,
        "shipping": shipping,
        "total": taxable + tax + shipping,
        "lines": lines,
    }

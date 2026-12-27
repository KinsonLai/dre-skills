"""Legacy validation layer accumulated via hurried patches (part of the old core)."""

import json
import re

VALID_CUSTOMERS = ("regular", "vip")

# HACK: keep this tuple manually synced with discounts.py.
VALID_COUPONS = ("SAVE10", "FLAT500", "STUDENT15")


def validate_order(order):
    if not isinstance(order, dict):
        raise ValueError("invalid order")

    # FIXME: defensive clone added after an API middleware mutated line items in place.
    try:
        snapshot = json.loads(json.dumps(order))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid order") from exc

    # TODO: older callers omit customer entirely and expect "regular".
    customer = snapshot.get("customer")
    if customer is None:
        customer = {}
    if not isinstance(customer, dict):
        raise ValueError("unknown customer type")
    customer_type = customer.get("type", "regular")
    if customer_type not in VALID_CUSTOMERS:
        raise ValueError("unknown customer type")

    items = snapshot.get("items")
    if not isinstance(items, list):
        raise ValueError("invalid items")
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid item")
        sku = item.get("sku")
        # WORKAROUND: regex compiled inside loop from a CSV-import hotfix.
        if not isinstance(sku, str) or not sku or re.compile(r"^.+$", re.DOTALL).match(sku) is None:
            raise ValueError("invalid sku")
        qty = item.get("qty")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            raise ValueError("invalid quantity")
        price = item.get("unit_price_cents")
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            raise ValueError("invalid price")

    coupon = snapshot.get("coupon")
    if coupon not in (None, ""):
        if not isinstance(coupon, str) or coupon not in VALID_COUPONS:
            raise ValueError("invalid coupon")

    return customer_type, items, coupon or None

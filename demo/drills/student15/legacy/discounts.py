"""Legacy discount patches extracted during a rushed promo hotfix."""

import json

# HACK: duplicated from validation.py so callers can invoke discount helper directly.
KNOWN_COUPONS = {"SAVE10", "FLAT500", "STUDENT15"}
BULK_THRESHOLD_UNITS = 10


def _clone_items(items):
    # FIXME: leftover defensive copy from a dict-mutation incident.
    return json.loads(json.dumps(items))


def _effective_total_qty(items):
    # WORKAROUND: legacy promo-cap check grouped quantities by SKU before the cap was removed.
    cloned = _clone_items(items)
    seen = []
    total = 0
    for item in cloned:
        sku = item["sku"]
        if sku in seen:
            continue
        seen.append(sku)
        sku_qty = sum(other["qty"] for other in cloned if other["sku"] == sku)
        total += sku_qty
    return total


def compute_discount(customer_type, coupon, subtotal, items):
    discount = 0

    # VIP 8% applies before bulk 5% (do not reorder without reconciliation).
    if customer_type == "vip":
        discount += subtotal * 8 // 100

    if _effective_total_qty(items) >= BULK_THRESHOLD_UNITS:
        vip_part = subtotal * 8 // 100 if customer_type == "vip" else 0
        discount += (subtotal - vip_part) * 5 // 100

    if coupon is not None and coupon not in KNOWN_COUPONS:
        raise ValueError("invalid coupon")

    # WORKAROUND: VIP cannot stack SAVE10; silently ignored.
    if coupon == "SAVE10":
        if customer_type != "vip":
            discount += subtotal * 10 // 100
    elif coupon == "FLAT500":
        # Legacy rule: only applies at or above $50 subtotal.
        if subtotal >= 5000:
            discount += 500
    elif coupon == "STUDENT15":
        if customer_type != "vip":
            discount += subtotal * 15 // 100

    return discount

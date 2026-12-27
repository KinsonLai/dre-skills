"""Reconstructed pricing core: pure integer cents, single-pass aggregation, table-driven coupons."""

from .coupons import COUPONS

SHIPPING_CENTS = 799
FREE_SHIPPING_FROM = 5000
TAX_PERCENT = 8
VIP_PERCENT = 8
BULK_PERCENT = 5
BULK_QTY = 10


def _validate(order):
    if not isinstance(order, dict):
        raise ValueError("invalid order")

    customer = order.get("customer") or {}
    if not isinstance(customer, dict):
        raise ValueError("unknown customer type")
    customer_type = customer.get("type", "regular")
    if customer_type not in ("regular", "vip"):
        raise ValueError("unknown customer type")

    items = order.get("items")
    if not isinstance(items, list):
        raise ValueError("invalid items")
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid item")
        sku = item.get("sku")
        if not isinstance(sku, str) or not sku:
            raise ValueError("invalid sku")
        qty = item.get("qty")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            raise ValueError("invalid quantity")
        price = item.get("unit_price_cents")
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            raise ValueError("invalid price")

    coupon = order.get("coupon")
    if coupon in (None, ""):
        return customer_type, items, None
    if not isinstance(coupon, str) or coupon not in COUPONS:
        raise ValueError("invalid coupon")
    return customer_type, items, coupon


def _discount(customer_type, coupon, subtotal, total_qty):
    vip = (subtotal * VIP_PERCENT // 100) if customer_type == "vip" else 0
    bulk = ((subtotal - vip) * BULK_PERCENT // 100) if total_qty >= BULK_QTY else 0
    extra = 0
    if coupon is not None:
        rule = COUPONS[coupon]
        if (customer_type != "vip" or rule.vip_allowed) and subtotal >= rule.min_subtotal:
            extra = (subtotal * rule.value // 100) if rule.kind == "percent" else rule.value
    return vip + bulk + extra


def _tax(taxable):
    return (taxable * TAX_PERCENT + 50) // 100


def _shipping(customer_type, taxable, items):
    if not items or customer_type == "vip" or taxable >= FREE_SHIPPING_FROM:
        return 0
    return SHIPPING_CENTS


def calculate(order):
    customer_type, items, coupon = _validate(order)
    lines = []
    subtotal = 0
    total_qty = 0
    for item in items:
        line_total = item["qty"] * item["unit_price_cents"]
        subtotal += line_total
        total_qty += item["qty"]
        lines.append({"sku": item["sku"], "qty": item["qty"], "line_total": line_total})

    discount = _discount(customer_type, coupon, subtotal, total_qty)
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

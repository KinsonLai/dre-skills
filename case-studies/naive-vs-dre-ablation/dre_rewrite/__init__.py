"""DRE reconstruction built from ledger.jsonl (K-001..K-008) behind the import firewall."""
from __future__ import annotations

from dataclasses import dataclass

TAX_RATE_BPS = 825
VOLUME_SEATS_MIN = 10
GRACE_DAYS = 3
LATE_FEE_CENTS = 1500
VALID_PLANS = frozenset({"standard", "enterprise"})
KNOWN_PROMOS = frozenset({"LEGACY20"})


def _half_up_div(num: int, den: int) -> int:
    return (num + den // 2) // den


def _is_non_bool_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


@dataclass(frozen=True)
class InvoiceInput:
    plan: str
    seats: int
    unit_price_cents: int
    days_in_period: int
    days_used: int
    days_late: int
    promo: str | None
    addons: tuple[dict[str, object], ...]


def _parse_input(req: object) -> InvoiceInput:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    plan_raw = req.get("plan")
    plan = "standard" if plan_raw is None else plan_raw
    if plan not in VALID_PLANS:
        raise ValueError("unknown plan")

    seats = req.get("seats")
    if not _is_non_bool_int(seats) or seats < 0:
        raise ValueError("invalid seats")
    unit_price = req.get("unit_price_cents")
    if not _is_non_bool_int(unit_price) or unit_price < 0:
        raise ValueError("invalid unit_price_cents")

    days_in_period = req.get("days_in_period", 30)
    days_used = req.get("days_used", days_in_period)
    if (
        not _is_non_bool_int(days_in_period)
        or not _is_non_bool_int(days_used)
        or days_in_period <= 0
        or days_used < 0
        or days_used > days_in_period
    ):
        raise ValueError("invalid period")

    days_late = req.get("days_late", 0)
    if not _is_non_bool_int(days_late) or days_late < 0:
        raise ValueError("invalid days_late")

    promo = req.get("promo")
    if promo not in (None, "") and (not isinstance(promo, str) or promo not in KNOWN_PROMOS):
        raise ValueError("unknown promo")

    addons_raw = req.get("addons")
    addons_list = [] if addons_raw is None else addons_raw
    if not isinstance(addons_list, list):
        raise ValueError("invalid addons")
    clean_addons: list[dict[str, object]] = []
    for ad in addons_list:
        if not isinstance(ad, dict) or not isinstance(ad.get("code"), str) or not ad["code"]:
            raise ValueError("invalid addon")
        qty, price = ad.get("qty"), ad.get("price_cents")
        if not _is_non_bool_int(qty) or qty < 1 or not _is_non_bool_int(price) or price < 0:
            raise ValueError("invalid addon")
        clean_addons.append({"code": ad["code"], "qty": qty, "total_cents": qty * price})

    return InvoiceInput(plan, seats, unit_price, days_in_period, days_used, days_late, promo or None, tuple(clean_addons))


def _discount_cents(inv: InvoiceInput, subtotal: int) -> int:
    discount = 0
    if inv.promo == "LEGACY20" and inv.plan != "enterprise":
        discount += subtotal * 20 // 100
    if inv.seats >= VOLUME_SEATS_MIN:
        discount += (subtotal - discount) * 10 // 100
    return discount


def renew_invoice(req: dict) -> dict:
    inv = _parse_input(req)
    prorated_base = _half_up_div(inv.seats * inv.unit_price_cents * inv.days_used, inv.days_in_period)
    addons = [dict(line) for line in inv.addons]
    subtotal = prorated_base + sum(int(line["total_cents"]) for line in addons)
    discount = _discount_cents(inv, subtotal)
    taxable = subtotal - discount
    tax = _half_up_div(taxable * TAX_RATE_BPS, 10_000)
    late_fee = 0 if (inv.seats == 0 or inv.days_late <= GRACE_DAYS) else LATE_FEE_CENTS
    return {
        "plan": inv.plan,
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "tax_cents": tax,
        "late_fee_cents": late_fee,
        "total_cents": taxable + tax + late_fee,
        "addons": addons,
    }

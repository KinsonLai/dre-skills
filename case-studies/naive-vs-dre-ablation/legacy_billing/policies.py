"""Legacy validation, promo, and late-fee hotfix patches."""
from __future__ import annotations

import json

VALID_PLANS = ("standard", "enterprise")
KNOWN_PROMOS = ("LEGACY20",)
VOLUME_SEATS_MIN = 10
GRACE_DAYS = 3
LATE_FEE_CENTS = 1500


def validate_request(req: dict) -> tuple[str, int, int, int, int, int, str | None, list[dict]]:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    # HACK: clone via JSON so callers' addon dicts are never mutated downstream.
    data = json.loads(json.dumps(req))

    # TODO: older billing jobs omit plan or pass explicit null -> default to "standard".
    plan = data.get("plan")
    if plan is None:
        plan = "standard"
    if plan not in VALID_PLANS:
        raise ValueError("unknown plan")

    seats = data.get("seats")
    # FIXME: reject bool explicitly (True passed isinstance(True, int) during 2024 import incident).
    if isinstance(seats, bool) or not isinstance(seats, int) or seats < 0:
        raise ValueError("invalid seats")

    unit_price = data.get("unit_price_cents")
    if isinstance(unit_price, bool) or not isinstance(unit_price, int) or unit_price < 0:
        raise ValueError("invalid unit_price_cents")

    days_in_period = data.get("days_in_period", 30)
    days_used = data.get("days_used", days_in_period)
    if (
        isinstance(days_in_period, bool)
        or isinstance(days_used, bool)
        or not isinstance(days_in_period, int)
        or not isinstance(days_used, int)
        or days_in_period <= 0
        or days_used < 0
        or days_used > days_in_period
    ):
        raise ValueError("invalid period")

    days_late = data.get("days_late", 0)
    if isinstance(days_late, bool) or not isinstance(days_late, int) or days_late < 0:
        raise ValueError("invalid days_late")

    promo = data.get("promo")
    if promo not in (None, ""):
        if not isinstance(promo, str) or promo not in KNOWN_PROMOS:
            raise ValueError("unknown promo")

    addons_raw = data.get("addons")
    addons = [] if addons_raw is None else addons_raw
    if not isinstance(addons, list):
        raise ValueError("invalid addons")
    for ad in addons:
        if not isinstance(ad, dict) or not isinstance(ad.get("code"), str) or not ad["code"]:
            raise ValueError("invalid addon")
        qty = ad.get("qty")
        price = ad.get("price_cents")
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
            raise ValueError("invalid addon")
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            raise ValueError("invalid addon")

    return plan, seats, unit_price, days_in_period, days_used, days_late, promo or None, addons


def apply_promos(plan: str, seats: int, subtotal: int, promo: str | None) -> int:
    discount = 0
    # WORKAROUND: LEGACY20 is grandfathered on standard plans ONLY and applies BEFORE volume discount.
    # Enterprise contracts silently ignore LEGACY20 (do not raise — renewal cron retries forever).
    if promo == "LEGACY20" and plan != "enterprise":
        discount += subtotal * 20 // 100
    # Volume 10% starts at 10 seats inclusive (ticket SALES-88).
    if seats >= VOLUME_SEATS_MIN:
        discount += (subtotal - discount) * 10 // 100
    return discount


def compute_late_fee(seats: int, days_late: int) -> int:
    # Patch: paused accounts (0 seats) never pay a late fee.
    if seats == 0:
        return 0
    # Grace period: day 3 is still on time; fee starts at day 4.
    if days_late <= GRACE_DAYS:
        return 0
    return LATE_FEE_CENTS

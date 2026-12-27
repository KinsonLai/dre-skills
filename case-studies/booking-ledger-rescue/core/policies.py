"""Pure pricing, waiver, coupon, and booking-window policies."""

from __future__ import annotations

from .models import Coupon, DomainError, MAX_BOOKING_WINDOW_DAYS, Slot, Waiver


def require_non_negative_int(value: object, label: str = "amount") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DomainError(f"invalid {label}")
    return value


def is_within_booking_window(slot: Slot, now_day: int) -> bool:
    require_non_negative_int(now_day, "day")
    delta = slot.day - now_day
    return 0 <= delta <= MAX_BOOKING_WINDOW_DAYS


def effective_waiver_cents(waivers: list[Waiver], day: int) -> int:
    # Single authoritative policy (fixes B3): overlapping waivers resolve to the largest single active waiver.
    active = [w.amount_cents for w in waivers if w.active and w.day == day]
    return max(active, default=0)


def compute_quote(
    slot: Slot,
    *,
    waivers: list[Waiver],
    coupon: Coupon | None,
    coupon_used_count: int,
    coupon_requested: bool,
) -> dict[str, int]:
    base = require_non_negative_int(slot.price_cents, "price")
    raw_fee = require_non_negative_int(slot.fee_cents, "fee")
    waiver = effective_waiver_cents(waivers, slot.day)
    fee = max(0, raw_fee - waiver)

    discount = 0
    if coupon_requested:
        if coupon is None:
            raise DomainError("invalid coupon")
        # Fixes B3b: coupon evaluation stays explicit regardless of active fee waivers.
        if coupon_used_count < coupon.limit:
            discount = base * coupon.percent // 100

    total = max(0, base - discount + fee)
    return {"base": base, "fee": fee, "discount": discount, "total": total}

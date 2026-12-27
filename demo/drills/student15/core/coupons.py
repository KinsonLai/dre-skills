"""Data-driven coupon table. Adding a coupon is a single-entry edit."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CouponRule:
    kind: str
    value: int
    vip_allowed: bool = True
    min_subtotal: int = 0


COUPONS = {
    "SAVE10": CouponRule(kind="percent", value=10, vip_allowed=False),
    "FLAT500": CouponRule(kind="flat", value=500, min_subtotal=5000),
    "STUDENT15": CouponRule(kind="percent", value=15, vip_allowed=False),
}

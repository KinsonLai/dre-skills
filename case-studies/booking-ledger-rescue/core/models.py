"""Explicit domain models, transition table, and errors."""

from __future__ import annotations

from dataclasses import dataclass

MAX_BOOKING_WINDOW_DAYS = 30
VALID_STATUSES = ("pending", "paid_declared", "confirmed", "cancelled")
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"paid_declared", "confirmed", "cancelled"}),
    "paid_declared": frozenset({"confirmed", "cancelled"}),
    "confirmed": frozenset({"cancelled"}),
    "cancelled": frozenset(),
}


class DomainError(ValueError):
    """Explicit domain validation/state error."""


@dataclass(frozen=True)
class Slot:
    slot_id: str
    day: int
    price_cents: int
    fee_cents: int
    booked_by: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.slot_id,
            "day": self.day,
            "price_cents": self.price_cents,
            "fee_cents": self.fee_cents,
            "booked_by": self.booked_by,
        }


@dataclass(frozen=True)
class Waiver:
    day: int
    amount_cents: int
    active: bool = True


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int
    limit: int


@dataclass(frozen=True)
class Booking:
    booking_id: str
    user_id: str
    slot_id: str
    status: str
    charged_cents: int
    fee_cents: int
    discount_cents: int
    coupon_code: str | None
    day: int

    def to_dict(self) -> dict:
        return {
            "id": self.booking_id,
            "user_id": self.user_id,
            "slot_id": self.slot_id,
            "status": self.status,
            "charged_cents": self.charged_cents,
            "fee_cents": self.fee_cents,
            "discount_cents": self.discount_cents,
            "coupon_code": self.coupon_code,
            "day": self.day,
        }


@dataclass(frozen=True)
class Page:
    total: int
    page: int
    page_size: int
    items: list[dict]

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "page": self.page,
            "page_size": self.page_size,
            "items": list(self.items),
        }

"""Explicit in-memory repository seam mirroring transactional invariants."""

from __future__ import annotations

from dataclasses import replace

from .models import ALLOWED_TRANSITIONS, Booking, Coupon, DomainError, Slot, Waiver


class LedgerStore:
    def __init__(self) -> None:
        self._slots: dict[str, Slot] = {}
        self._bookings: dict[str, Booking] = {}
        self._credits: dict[str, int] = {}
        self._coupons: dict[str, Coupon] = {}
        self._redemptions: dict[str, str] = {}
        self._waivers: list[Waiver] = []
        self._idempotency: dict[tuple[str, str], str] = {}
        self._next_id: int = 1

    def add_slot(self, slot_id: str, day: int, price_cents: int, fee_cents: int = 0) -> None:
        self._slots[slot_id] = Slot(slot_id=slot_id, day=day, price_cents=price_cents, fee_cents=fee_cents)

    def set_credits(self, user_id: str, amount: int) -> None:
        self._credits[user_id] = amount

    def get_credits(self, user_id: str) -> int:
        return self._credits.get(user_id, 0)

    def add_coupon(self, code: str, percent: int, limit: int) -> None:
        self._coupons[code] = Coupon(code=code, percent=percent, limit=limit)

    def add_waiver(self, day: int, amount_cents: int, active: bool = True) -> None:
        self._waivers.append(Waiver(day=day, amount_cents=amount_cents, active=active))

    def get_slot(self, slot_id: str) -> Slot | None:
        return self._slots.get(slot_id)

    def all_slots(self) -> list[Slot]:
        return list(self._slots.values())

    def get_booking(self, booking_id: str) -> Booking | None:
        return self._bookings.get(booking_id)

    def all_bookings(self) -> list[Booking]:
        return sorted(self._bookings.values(), key=lambda b: b.booking_id)

    def get_by_idempotency(self, user_id: str, key: str) -> Booking | None:
        bid = self._idempotency.get((user_id, key))
        return self._bookings.get(bid) if bid is not None else None

    def get_coupon(self, code: str) -> Coupon | None:
        return self._coupons.get(code)

    def coupon_redemptions(self, code: str) -> int:
        return sum(1 for val in self._redemptions.values() if val == code)

    def active_waivers(self) -> list[Waiver]:
        return list(self._waivers)

    def save_new_booking(
        self,
        *,
        user_id: str,
        slot: Slot,
        charged_cents: int,
        fee_cents: int,
        discount_cents: int,
        coupon_code: str | None,
        idempotency_key: str | None,
    ) -> Booking:
        balance = self.get_credits(user_id)
        if balance < charged_cents:
            raise DomainError("insufficient credits")
        booking_id = f"BK-{self._next_id:04d}"
        self._next_id += 1
        booking = Booking(
            booking_id=booking_id,
            user_id=user_id,
            slot_id=slot.slot_id,
            status="pending",
            charged_cents=charged_cents,
            fee_cents=fee_cents,
            discount_cents=discount_cents,
            coupon_code=coupon_code,
            day=slot.day,
        )
        self._credits[user_id] = balance - charged_cents
        self._bookings[booking_id] = booking
        self._slots[slot.slot_id] = replace(slot, booked_by=booking_id)
        if coupon_code:
            self._redemptions[booking_id] = coupon_code
        if idempotency_key is not None:
            self._idempotency[(user_id, idempotency_key)] = booking_id
        return booking

    def compare_and_set_status(self, booking_id: str, new_status: str) -> Booking:
        booking = self._bookings.get(booking_id)
        if booking is None:
            raise DomainError("booking not found")
        if new_status not in ALLOWED_TRANSITIONS:
            raise DomainError("invalid status")
        if new_status not in ALLOWED_TRANSITIONS[booking.status]:
            raise DomainError(f"invalid transition: {booking.status} -> {new_status}")
        updated = replace(booking, status=new_status)
        self._bookings[booking_id] = updated
        return updated

    def cancel_and_refund(self, booking_id: str, refund_cents: int) -> Booking:
        booking = self._bookings.get(booking_id)
        if booking is None:
            raise DomainError("booking not found")
        if booking.status == "cancelled":
            raise DomainError("already cancelled")
        updated = replace(booking, status="cancelled")
        self._bookings[booking_id] = updated
        slot = self._slots[booking.slot_id]
        self._slots[booking.slot_id] = replace(slot, booked_by=None)
        if booking.status in ("pending", "paid_declared"):
            self._credits[booking.user_id] = self.get_credits(booking.user_id) + refund_cents
            self._redemptions.pop(booking_id, None)
        return updated

    @classmethod
    def from_legacy_fixture(cls, fixture: dict) -> LedgerStore:
        store = cls()
        for sid, s in fixture["slots"].items():
            store._slots[sid] = Slot(
                slot_id=sid,
                day=s["day"],
                price_cents=s["price_cents"],
                fee_cents=s["fee_cents"],
                booked_by=s.get("booked_by"),
            )
        for uid, amt in fixture["credits"].items():
            store.set_credits(uid, amt)
        for code, c in fixture["coupons"].items():
            store.add_coupon(code, c["percent"], c["limit"])
        for w in fixture["waivers"]:
            store.add_waiver(w["day"], w["amount_cents"], w.get("active", True))
        return store

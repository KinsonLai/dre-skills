"""Application service operations built on pure policies and LedgerStore."""

from __future__ import annotations

from .models import DomainError, Page
from .policies import compute_quote, is_within_booking_window
from .store import LedgerStore


def create_booking(
    store: LedgerStore,
    user_id: str,
    slot_id: str,
    *,
    now_day: int = 0,
    coupon_code: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    # Fixes B1: idempotency lookup happens BEFORE availability check.
    if idempotency_key is not None:
        existing = store.get_by_idempotency(user_id, idempotency_key)
        if existing is not None:
            return existing.to_dict()

    slot = store.get_slot(slot_id)
    if slot is None:
        raise DomainError("slot not found")
    # Fixes B5: write path enforces the same 30-day booking window as read queries.
    if not is_within_booking_window(slot, now_day):
        raise DomainError("slot outside booking window")
    if slot.booked_by is not None:
        raise DomainError("slot unavailable")

    coupon = store.get_coupon(coupon_code) if coupon_code else None
    used = store.coupon_redemptions(coupon_code) if coupon_code else 0
    quote = compute_quote(
        slot,
        waivers=store.active_waivers(),
        coupon=coupon,
        coupon_used_count=used,
        coupon_requested=bool(coupon_code),
    )
    applied_coupon = coupon_code if quote["discount"] > 0 else None
    booking = store.save_new_booking(
        user_id=user_id,
        slot=slot,
        charged_cents=quote["total"],
        fee_cents=quote["fee"],
        discount_cents=quote["discount"],
        coupon_code=applied_coupon,
        idempotency_key=idempotency_key,
    )
    return booking.to_dict()


def transition_status(store: LedgerStore, booking_id: str, new_status: str) -> dict:
    # Fixes B4: atomic transition table prevents overwriting cancelled bookings.
    return store.compare_and_set_status(booking_id, new_status).to_dict()


def cancel_booking(store: LedgerStore, booking_id: str, *, cancel_day: int = 0) -> dict:
    booking = store.get_booking(booking_id)
    if booking is None:
        raise DomainError("booking not found")
    # Fixes B2: both pending and paid_declared cancellations refund credits and release coupons.
    return store.cancel_and_refund(booking_id, booking.charged_cents).to_dict()


def list_bookable_slots(store: LedgerStore, now_day: int) -> list[dict]:
    return [
        s.to_dict() for s in store.all_slots()
        if s.booked_by is None and is_within_booking_window(s, now_day)
    ]


def list_bookings(store: LedgerStore, *, page: int = 1, page_size: int = 10) -> dict:
    # Fixes B6: counts and sorts ALL bookings before slicing the requested page.
    all_rows = store.all_bookings()
    start = max(0, (page - 1) * page_size)
    end = start + page_size
    return Page(
        total=len(all_rows),
        page=page,
        page_size=page_size,
        items=[b.to_dict() for b in all_rows[start:end]],
    ).to_dict()

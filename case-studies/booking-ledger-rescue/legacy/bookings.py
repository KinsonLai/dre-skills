"""Legacy booking mutation actions."""

from .pricing import compute_charge


def create_booking(store, user_id, slot_id, *, now_day=0, coupon_code=None, idempotency_key=None):
    slot = store["slots"].get(slot_id)
    if slot is None:
        raise ValueError("slot not found")

    # BUG B1: availability checked BEFORE idempotency key, so retries fail as "slot taken".
    if slot.get("booked_by") is not None:
        raise ValueError("slot unavailable")

    if idempotency_key is not None:
        existing_id = store["idempotency"].get((user_id, idempotency_key))
        if existing_id is not None:
            return dict(store["bookings"][existing_id])

    # BUG B5: booking window check was only added to legacy/queries.py, omitted here.
    quote = compute_charge(slot, coupon_code, store, user_id)
    credits = store["credits"].get(user_id, 0)
    if credits < quote["total"]:
        raise ValueError("insufficient credits")

    store["credits"][user_id] = credits - quote["total"]
    booking_id = f"BK-{store['next_id']:04d}"
    store["next_id"] += 1
    booking = {
        "id": booking_id,
        "user_id": user_id,
        "slot_id": slot_id,
        "status": "pending",
        "charged_cents": quote["total"],
        "fee_cents": quote["fee"],
        "discount_cents": quote["discount"],
        "coupon_code": coupon_code if quote["discount"] > 0 else None,
        "day": slot["day"],
    }
    store["bookings"][booking_id] = booking
    slot["booked_by"] = booking_id
    if booking["coupon_code"]:
        store["redemptions"][booking_id] = booking["coupon_code"]
    if idempotency_key is not None:
        store["idempotency"][(user_id, idempotency_key)] = booking_id
    return dict(booking)


def transition_status(store, booking_id, new_status):
    booking = store["bookings"].get(booking_id)
    if booking is None:
        raise ValueError("booking not found")
    if new_status not in ("pending", "paid_declared", "confirmed", "cancelled"):
        raise ValueError("invalid status")
    # BUG B4: no transition guard — confirmed/paid_declared can overwrite cancelled.
    booking["status"] = new_status
    return dict(booking)


def cancel_booking(store, booking_id, *, cancel_day=0):
    booking = store["bookings"].get(booking_id)
    if booking is None:
        raise ValueError("booking not found")
    if booking["status"] == "cancelled":
        raise ValueError("already cancelled")

    prev = booking["status"]
    booking["status"] = "cancelled"
    slot = store["slots"][booking["slot_id"]]
    slot["booked_by"] = None

    # BUG B2: forgot to refund credits and release coupon redemption on paid_declared cancellations.
    if prev == "pending":
        store["credits"][booking["user_id"]] = store["credits"].get(booking["user_id"], 0) + booking["charged_cents"]
        store["redemptions"].pop(booking_id, None)
    return dict(booking)

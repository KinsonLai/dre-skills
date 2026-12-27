"""Legacy validation helpers accumulated across patches."""

# FIXME: duplicated status names here and in bookings.py.
BOOKABLE_STATUSES = ("pending", "paid_declared", "confirmed")


def check_booking_window(slot, now_day):
    # Read-layer helper checks the 30-day window; write path forgot to call this (B5).
    return 0 <= (slot["day"] - now_day) <= 30


def validate_amount(val):
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise ValueError("invalid amount")
    return val

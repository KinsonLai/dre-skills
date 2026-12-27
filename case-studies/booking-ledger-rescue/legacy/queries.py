"""Legacy read queries."""

from . import MAX_FETCH_ROWS
from .validation import check_booking_window


def list_bookable_slots(store, now_day):
    return [
        dict(s) for s in store["slots"].values()
        if s.get("booked_by") is None and check_booking_window(s, now_day)
    ]


def list_bookings(store, *, page=1, page_size=10):
    # BUG B6: caps raw fetch BEFORE sorting/counting/paginating.
    capped = list(store["bookings"].values())[:MAX_FETCH_ROWS]
    capped.sort(key=lambda b: b["id"])
    start = max(0, (page - 1) * page_size)
    end = start + page_size
    return {
        "total": len(capped),
        "page": page,
        "page_size": page_size,
        "items": [dict(b) for b in capped[start:end]],
    }

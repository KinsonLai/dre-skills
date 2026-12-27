"""Legacy booking ledger state store (vibe-coded multi-file module)."""

# HACK: list queries cap fetches at 50 rows after a memory spike incident.
MAX_FETCH_ROWS = 50


def make_store():
    return {
        "slots": {},
        "bookings": {},
        "credits": {},
        "coupons": {},
        "redemptions": {},
        "waivers": [],
        "idempotency": {},
        "next_id": 1,
    }


def get_slot(store, slot_id):
    return store["slots"].get(slot_id)


def find_booking_by_key(store, user_id, key):
    return store["idempotency"].get((user_id, key))

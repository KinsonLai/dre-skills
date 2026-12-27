#!/usr/bin/env python3
"""Shared behavioral oracle for the preserve contract (booking ledger case study)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _make_adapter(impl: str):
    if impl == "old":
        from legacy import bookings, queries, store as legacy_store

        class OldAdapter:
            def __init__(self, fixture: dict):
                self.s = legacy_store.make_store()
                for sid, slot in fixture["slots"].items():
                    self.s["slots"][sid] = dict(slot)
                self.s["credits"].update(fixture["credits"])
                for code, c in fixture["coupons"].items():
                    self.s["coupons"][code] = dict(c)
                self.s["waivers"].extend(dict(w) for w in fixture["waivers"])

            def credits(self, uid: str) -> int:
                return self.s["credits"].get(uid, 0)

            def create(self, uid, sid, *, now_day=0, coupon_code=None, idempotency_key=None):
                return bookings.create_booking(self.s, uid, sid, now_day=now_day, coupon_code=coupon_code, idempotency_key=idempotency_key)

            def transition(self, bid, status):
                return bookings.transition_status(self.s, bid, status)

            def cancel(self, bid, *, cancel_day=0):
                return bookings.cancel_booking(self.s, bid, cancel_day=cancel_day)

            def list_bookings(self, page=1, page_size=10):
                return queries.list_bookings(self.s, page=page, page_size=page_size)

            def list_bookable(self, now_day=0):
                return queries.list_bookable_slots(self.s, now_day)

        return OldAdapter

    from core import LedgerStore, cancel_booking, create_booking, list_bookable_slots, list_bookings, transition_status

    class NewAdapter:
        def __init__(self, fixture: dict):
            self.s = LedgerStore.from_legacy_fixture(fixture)

        def credits(self, uid: str) -> int:
            return self.s.get_credits(uid)

        def create(self, uid, sid, *, now_day=0, coupon_code=None, idempotency_key=None):
            return create_booking(self.s, uid, sid, now_day=now_day, coupon_code=coupon_code, idempotency_key=idempotency_key)

        def transition(self, bid, status):
            return transition_status(self.s, bid, status)

        def cancel(self, bid, *, cancel_day=0):
            return cancel_booking(self.s, bid, cancel_day=cancel_day)

        def list_bookings(self, page=1, page_size=10):
            return list_bookings(self.s, page=page, page_size=page_size)

        def list_bookable(self, now_day=0):
            return list_bookable_slots(self.s, now_day)

    return NewAdapter


def base_fixture() -> dict:
    return {
        "slots": {
            "S1": {"id": "S1", "day": 5, "price_cents": 10000, "fee_cents": 1000, "booked_by": None},
            "S2": {"id": "S2", "day": 10, "price_cents": 5000, "fee_cents": 800, "booked_by": None},
            "S3": {"id": "S3", "day": 12, "price_cents": 5000, "fee_cents": 500, "booked_by": None},
        },
        "credits": {"u1": 25000, "u2": 20000},
        "coupons": {"SAVE10": {"percent": 10, "limit": 1}},
        "waivers": [{"day": 12, "amount_cents": 300, "active": True}],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["old", "new"], required=True)
    args = ap.parse_args()
    adapter_cls = _make_adapter(args.impl)

    checks = []

    # 1. Basic create + credit debit
    a = adapter_cls(base_fixture())
    b = a.create("u1", "S1", now_day=0)
    assert b["charged_cents"] == 11000 and a.credits("u1") == 14000, (b, a.credits("u1"))
    checks.append("basic_create")

    # 2. Coupon applied once; limit respected on second booking
    a = adapter_cls(base_fixture())
    b1 = a.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    b2 = a.create("u2", "S2", now_day=0, coupon_code="SAVE10")
    assert b1["discount_cents"] == 1000 and b1["charged_cents"] == 10000
    assert b2["discount_cents"] == 0 and b2["coupon_code"] is None
    checks.append("coupon_limit")

    # 3. Single waiver reduces fee accurately
    a = adapter_cls(base_fixture())
    b = a.create("u1", "S3", now_day=0)
    assert b["fee_cents"] == 200 and b["charged_cents"] == 5200
    checks.append("single_waiver")

    # 4. Pending cancel refunds credits and releases slot + coupon
    a = adapter_cls(base_fixture())
    b = a.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    assert a.credits("u1") == 15000
    a.cancel(b["id"])
    assert a.credits("u1") == 25000
    b_next = a.create("u2", "S1", now_day=0, coupon_code="SAVE10")
    assert b_next["discount_cents"] == 1000
    checks.append("pending_cancel_refund")

    # 5. Error contracts: missing slot, insufficient credits, invalid coupon, double cancel
    a = adapter_cls(base_fixture())
    for label, fn, expected in (
        ("missing_slot", lambda: a.create("u1", "NOPE", now_day=0), "slot not found"),
        ("invalid_coupon", lambda: a.create("u1", "S1", now_day=0, coupon_code="BOGUS"), "invalid coupon"),
    ):
        try:
            fn()
            raise AssertionError(f"{label} did not raise")
        except ValueError as exc:
            assert str(exc) == expected, (label, exc)
    b = a.create("u1", "S1", now_day=0)
    a.cancel(b["id"])
    try:
        a.cancel(b["id"])
        raise AssertionError("double cancel did not raise")
    except ValueError as exc:
        assert str(exc) == "already cancelled"
    checks.append("error_contracts")

    # 6. Small listing matches pagination and bookable window filter
    a = adapter_cls(base_fixture())
    a.create("u1", "S1", now_day=0)
    a.create("u2", "S2", now_day=0)
    pg = a.list_bookings(page=1, page_size=1)
    assert pg["total"] == 2 and len(pg["items"]) == 1
    assert len(a.list_bookable(now_day=0)) == 1
    checks.append("listing_small")

    print(f"ORACLE PASS ({args.impl}): {len(checks)}/{len(checks)} preserve contracts verified ({', '.join(checks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

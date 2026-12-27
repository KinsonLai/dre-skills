#!/usr/bin/env python3
"""Reproduce all 6 latent bugs (B1-B6) in legacy/ and verify core/ fixes them."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from oracle import _make_adapter  # noqa: E402


def _fixture():
    return {
        "slots": {
            "S1": {"id": "S1", "day": 5, "price_cents": 10000, "fee_cents": 1000, "booked_by": None},
            "FAR": {"id": "FAR", "day": 45, "price_cents": 10000, "fee_cents": 500, "booked_by": None},
        },
        "credits": {"u1": 50000},
        "coupons": {"SAVE10": {"percent": 10, "limit": 1}},
        "waivers": [
            {"day": 5, "amount_cents": 600, "active": True},
            {"day": 5, "amount_cents": 700, "active": True},
        ],
    }


def main() -> int:
    old_cls = _make_adapter("old")
    new_cls = _make_adapter("new")
    results = []

    # B1: Idempotency retry masked by slot availability check
    o, n = old_cls(_fixture()), new_cls(_fixture())
    first_o = o.create("u1", "S1", now_day=0, idempotency_key="retry-1")
    first_n = n.create("u1", "S1", now_day=0, idempotency_key="retry-1")
    try:
        o.create("u1", "S1", now_day=0, idempotency_key="retry-1")
        b1_old = "returned_ok"
    except ValueError as exc:
        b1_old = f"error:{exc}"
    b1_new = n.create("u1", "S1", now_day=0, idempotency_key="retry-1")
    assert b1_old == "error:slot unavailable" and b1_new["id"] == first_n["id"]
    results.append({"id": "B1", "legacy": b1_old, "core": "idempotent_return_same_id", "fixed": True})

    # B2: Cancel on paid_declared forgets credit refund & coupon release
    fix_o = _fixture()
    fix_o["waivers"] = []
    o, n = old_cls(fix_o), new_cls(fix_o)
    bo = o.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    bn = n.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    o.transition(bo["id"], "paid_declared")
    n.transition(bn["id"], "paid_declared")
    o.cancel(bo["id"])
    n.cancel(bn["id"])
    assert o.credits("u1") == 40000 and n.credits("u1") == 50000
    results.append({"id": "B2", "legacy": f"credits_after_cancel={o.credits('u1')}", "core": f"credits_after_cancel={n.credits('u1')}", "fixed": True})

    # B3: Overlapping waivers double-subtract and silently ignore coupon
    o, n = old_cls(_fixture()), new_cls(_fixture())
    bo = o.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    bn = n.create("u1", "S1", now_day=0, coupon_code="SAVE10")
    assert bo["fee_cents"] == 0 and bo["discount_cents"] == 0
    assert bn["fee_cents"] == 300 and bn["discount_cents"] == 1000
    results.append({
        "id": "B3",
        "legacy": f"fee={bo['fee_cents']},discount={bo['discount_cents']}",
        "core": f"fee={bn['fee_cents']},discount={bn['discount_cents']}",
        "fixed": True,
    })

    # B4: Stale transition overwrites cancelled booking
    o, n = old_cls(_fixture()), new_cls(_fixture())
    bo, bn = o.create("u1", "S1", now_day=0), n.create("u1", "S1", now_day=0)
    o.cancel(bo["id"])
    n.cancel(bn["id"])
    after_o = o.transition(bo["id"], "confirmed")
    try:
        n.transition(bn["id"], "confirmed")
        raise AssertionError("core allowed cancelled -> confirmed")
    except ValueError as exc:
        b4_new = f"error:{exc}"
    assert after_o["status"] == "confirmed"
    results.append({"id": "B4", "legacy": f"status={after_o['status']}", "core": b4_new, "fixed": True})

    # B5: Missing write-side 30-day booking window check
    o, n = old_cls(_fixture()), new_cls(_fixture())
    assert len(o.list_bookable(now_day=0)) == 1
    bo = o.create("u1", "FAR", now_day=0)
    try:
        n.create("u1", "FAR", now_day=0)
        raise AssertionError("core allowed day=45 booking")
    except ValueError as exc:
        b5_new = f"error:{exc}"
    results.append({"id": "B5", "legacy": f"created={bo['id']}", "core": b5_new, "fixed": True})

    # B6: Pagination caps at 50 rows before counting/slicing
    big_slots = {
        f"S{k:03d}": {"id": f"S{k:03d}", "day": k % 20, "price_cents": 1000, "fee_cents": 0, "booked_by": None}
        for k in range(60)
    }
    big_fix = {"slots": big_slots, "credits": {"u1": 500000}, "coupons": {}, "waivers": []}
    o, n = old_cls(big_fix), new_cls(big_fix)
    for k in range(60):
        o.create("u1", f"S{k:03d}", now_day=0)
        n.create("u1", f"S{k:03d}", now_day=0)
    po, pn = o.list_bookings(page=6, page_size=10), n.list_bookings(page=6, page_size=10)
    assert po["total"] == 50 and len(po["items"]) == 0 and pn["total"] == 60 and len(pn["items"]) == 10
    results.append({
        "id": "B6",
        "legacy": f"total={po['total']},page6_items={len(po['items'])}",
        "core": f"total={pn['total']},page6_items={len(pn['items'])}",
        "fixed": True,
    })

    print(json.dumps({"findings_reproduced": len(results), "findings": results}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

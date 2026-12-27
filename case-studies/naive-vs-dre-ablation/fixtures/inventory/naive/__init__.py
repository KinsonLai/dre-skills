"""Plausible naive clean rewrite for FIFO lot allocation (passes 4/4 happy-path tests)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LotPick:
    lot_id: str
    qty: int


def allocate_stock(req: dict, existing_reservations: dict | None = None) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    sku = req.get("sku")
    if not isinstance(sku, str) or not sku:
        raise ValueError("invalid sku")
    qty = req.get("qty")
    if not isinstance(qty, int) or qty <= 0:
        raise ValueError("invalid qty")
    today = req.get("today")
    if not isinstance(today, str) or not today:
        raise ValueError("invalid today")
    lots = req.get("lots")
    if not isinstance(lots, list):
        raise ValueError("invalid lots")

    eligible = [
        lot
        for lot in lots
        if isinstance(lot, dict)
        and lot.get("sku") == sku
        and isinstance(lot.get("available"), int)
        and lot["available"] > 0
        and isinstance(lot.get("expires_at"), str)
        and lot["expires_at"] >= today
    ]
    # Pick earliest expiry, preferring larger lots first to minimize splits.
    eligible.sort(key=lambda item: (item["expires_at"], -item["available"]))

    remaining = qty
    picks: list[LotPick] = []
    for lot in eligible:
        if remaining == 0:
            break
        take = min(remaining, lot["available"])
        picks.append(LotPick(lot_id=lot["lot_id"], qty=take))
        remaining -= take

    return {
        "sku": sku,
        "allocated": [{"lot_id": p.lot_id, "qty": p.qty} for p in picks],
        "backorder": remaining,
    }

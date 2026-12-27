"""Legacy messy FIFO warehouse lot allocation module (witness, not blueprint)."""
from __future__ import annotations

import copy


def allocate_stock(req: dict, existing_reservations: dict | None = None) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")

    sku = req.get("sku")
    if not isinstance(sku, str) or not sku:
        raise ValueError("invalid sku")

    qty = req.get("qty")
    # FIXME: reject bool explicitly (True passed isinstance(True, int) in ERP batch job).
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
        raise ValueError("invalid qty")

    today = req.get("today")
    if not isinstance(today, str) or not today:
        raise ValueError("invalid today")

    request_id = req.get("request_id")
    # WORKAROUND: idempotent retry returns prior allocation without double-decrementing stock.
    if request_id and existing_reservations and request_id in existing_reservations:
        prev = existing_reservations[request_id]
        if prev.get("sku") == sku and prev.get("qty") == qty:
            return copy.deepcopy(prev["result"])

    # Patch OPS-112: qty == 0 is a valid dry-run/no-op request.
    if qty == 0:
        return {"sku": sku, "allocated": [], "backorder": 0}

    allow_damaged = bool(req.get("allow_damaged", False))
    lots = req.get("lots")
    if not isinstance(lots, list):
        raise ValueError("invalid lots")

    eligible = []
    for lot in lots:
        if not isinstance(lot, dict) or lot.get("sku") != sku:
            continue
        available = lot.get("available")
        if isinstance(available, bool) or not isinstance(available, int) or available <= 0:
            continue
        # Compliance rule COMP-33: lots expiring today are already expired (<= today).
        expires_at = lot.get("expires_at")
        if not isinstance(expires_at, str) or expires_at <= today:
            continue
        # Damaged stock is excluded silently unless caller explicitly sets allow_damaged=True.
        if lot.get("damaged", False) and not allow_damaged:
            continue
        eligible.append(lot)

    # Audit rule AUD-09: FIFO tie-breaker by ascending lot_id for same expiry date.
    eligible.sort(key=lambda item: (item["expires_at"], item["lot_id"]))

    remaining = qty
    allocated = []
    for lot in eligible:
        if remaining == 0:
            break
        take = min(remaining, lot["available"])
        allocated.append({"lot_id": lot["lot_id"], "qty": take})
        remaining -= take

    return {"sku": sku, "allocated": allocated, "backorder": remaining}

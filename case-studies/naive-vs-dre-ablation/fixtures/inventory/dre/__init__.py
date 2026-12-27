"""DRE reconstruction for FIFO lot allocation built from ledger.jsonl behind the firewall."""
from __future__ import annotations

import copy
from dataclasses import dataclass


def _is_non_bool_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


@dataclass(frozen=True)
class LotRecord:
    lot_id: str
    sku: str
    available: int
    expires_at: str
    damaged: bool


def _parse_lots(raw_lots: object, sku: str, today: str, allow_damaged: bool) -> list[LotRecord]:
    if not isinstance(raw_lots, list):
        raise ValueError("invalid lots")
    eligible: list[LotRecord] = []
    for lot in raw_lots:
        if not isinstance(lot, dict) or lot.get("sku") != sku:
            continue
        available = lot.get("available")
        expires_at = lot.get("expires_at")
        if not _is_non_bool_int(available) or available <= 0:
            continue
        if not isinstance(expires_at, str) or expires_at <= today:
            continue
        damaged = bool(lot.get("damaged", False))
        if damaged and not allow_damaged:
            continue
        eligible.append(LotRecord(lot_id=str(lot["lot_id"]), sku=sku, available=available, expires_at=expires_at, damaged=damaged))
    eligible.sort(key=lambda item: (item.expires_at, item.lot_id))
    return eligible


def allocate_stock(req: dict, existing_reservations: dict | None = None) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    sku = req.get("sku")
    if not isinstance(sku, str) or not sku:
        raise ValueError("invalid sku")
    qty = req.get("qty")
    if not _is_non_bool_int(qty) or qty < 0:
        raise ValueError("invalid qty")
    today = req.get("today")
    if not isinstance(today, str) or not today:
        raise ValueError("invalid today")

    request_id = req.get("request_id")
    if request_id and existing_reservations and request_id in existing_reservations:
        prev = existing_reservations[request_id]
        if prev.get("sku") == sku and prev.get("qty") == qty:
            return copy.deepcopy(prev["result"])
    if qty == 0:
        return {"sku": sku, "allocated": [], "backorder": 0}

    eligible = _parse_lots(req.get("lots"), sku, today, bool(req.get("allow_damaged", False)))
    remaining = qty
    allocated = []
    for lot in eligible:
        if remaining == 0:
            break
        take = min(remaining, lot.available)
        allocated.append({"lot_id": lot.lot_id, "qty": take})
        remaining -= take
    return {"sku": sku, "allocated": allocated, "backorder": remaining}

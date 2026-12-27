"""DRE reconstruction for shipping quotes built from ledger.jsonl behind the firewall."""
from __future__ import annotations

from dataclasses import dataclass

BASE_DOMESTIC_CENTS = 699
BASE_INTL_CENTS = 1499
WEIGHT_TIER_G = 500
OVERWEIGHT_STEP_G = 500
OVERWEIGHT_FEE_CENTS = 400
FREE_SHIP_THRESHOLD_CENTS = 7500
HAZMAT_SURCHARGE_CENTS = 1200
EXPRESS_SURCHARGE_CENTS = 1500
VALID_SERVICES = frozenset({"ground", "express"})


def _is_non_bool_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


@dataclass(frozen=True)
class ShippingRequest:
    country: str
    service: str
    weight_grams: int
    subtotal_cents: int
    discount_cents: int
    hazmat: bool
    po_box: bool


def _parse_shipping(req: object) -> ShippingRequest:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    country_raw = req.get("country")
    country = "US" if country_raw is None else country_raw
    if not isinstance(country, str) or len(country) != 2:
        raise ValueError("invalid country")
    service = req.get("service", "ground")
    if service not in VALID_SERVICES:
        raise ValueError("unknown service")
    weight = req.get("weight_grams")
    subtotal = req.get("subtotal_cents")
    discount = req.get("discount_cents", 0)
    if not _is_non_bool_int(weight) or weight < 0:
        raise ValueError("invalid weight_grams")
    if not _is_non_bool_int(subtotal) or subtotal < 0:
        raise ValueError("invalid subtotal_cents")
    if not _is_non_bool_int(discount) or discount < 0:
        raise ValueError("invalid discount_cents")
    return ShippingRequest(
        country=country.upper(),
        service=service,
        weight_grams=weight,
        subtotal_cents=subtotal,
        discount_cents=discount,
        hazmat=bool(req.get("hazmat", False)),
        po_box=bool(req.get("po_box", False)),
    )


def quote_shipping(req: dict) -> dict:
    sr = _parse_shipping(req)
    downgraded = sr.country == "US" and sr.po_box and sr.service == "express"
    effective_service = "ground" if downgraded else sr.service
    note = "downgraded_po_box" if downgraded else None

    extra_steps = 0 if sr.weight_grams <= WEIGHT_TIER_G else (sr.weight_grams - WEIGHT_TIER_G + OVERWEIGHT_STEP_G - 1) // OVERWEIGHT_STEP_G
    base_fee = BASE_DOMESTIC_CENTS if sr.country == "US" else BASE_INTL_CENTS
    shipping_cents = base_fee + extra_steps * OVERWEIGHT_FEE_CENTS

    net_subtotal = max(0, sr.subtotal_cents - sr.discount_cents)
    if sr.country == "US" and effective_service == "ground" and not sr.hazmat and net_subtotal >= FREE_SHIP_THRESHOLD_CENTS:
        shipping_cents = 0
    if effective_service == "express":
        shipping_cents += EXPRESS_SURCHARGE_CENTS
    if sr.hazmat:
        shipping_cents += HAZMAT_SURCHARGE_CENTS

    return {
        "country": sr.country,
        "service": effective_service,
        "shipping_cents": shipping_cents,
        "free_shipping": shipping_cents == 0,
        "note": note,
    }

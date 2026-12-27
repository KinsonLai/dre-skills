"""Plausible naive clean rewrite for shipping quotes (passes 4/4 happy-path tests)."""
from __future__ import annotations

BASE_DOMESTIC_CENTS = 699
BASE_INTL_CENTS = 1499
WEIGHT_TIER_G = 500
OVERWEIGHT_FEE_CENTS = 400
FREE_SHIP_THRESHOLD_CENTS = 7500
HAZMAT_SURCHARGE_CENTS = 1200
EXPRESS_SURCHARGE_CENTS = 1500
VALID_SERVICES = {"ground", "express"}


def quote_shipping(req: dict) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")
    country = req.get("country", "US")
    if not isinstance(country, str) or len(country) != 2:
        raise ValueError("invalid country")
    country = country.upper()

    service = req.get("service", "ground")
    if service not in VALID_SERVICES:
        raise ValueError("unknown service")

    weight = req.get("weight_grams")
    if not isinstance(weight, int) or weight < 0:
        raise ValueError("invalid weight_grams")

    subtotal = req.get("subtotal_cents")
    if not isinstance(subtotal, int) or subtotal < 0:
        raise ValueError("invalid subtotal_cents")

    hazmat = bool(req.get("hazmat", False))
    po_box = bool(req.get("po_box", False))
    if country == "US" and po_box and service == "express":
        raise ValueError("express unavailable for PO box")

    extra_steps = 0 if weight < WEIGHT_TIER_G else 1 + (weight - WEIGHT_TIER_G) // 500
    base_fee = BASE_DOMESTIC_CENTS if country == "US" else BASE_INTL_CENTS
    shipping_cents = base_fee + extra_steps * OVERWEIGHT_FEE_CENTS

    if country == "US" and service == "ground" and subtotal >= FREE_SHIP_THRESHOLD_CENTS:
        shipping_cents = 0
    if service == "express":
        shipping_cents += EXPRESS_SURCHARGE_CENTS
    if hazmat:
        shipping_cents += HAZMAT_SURCHARGE_CENTS

    return {
        "country": country,
        "service": service,
        "shipping_cents": shipping_cents,
        "free_shipping": shipping_cents == 0,
        "note": None,
    }

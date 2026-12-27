"""Legacy messy shipping & hazmat fee module (witness, not blueprint)."""
from __future__ import annotations

BASE_DOMESTIC_CENTS = 699
BASE_INTL_CENTS = 1499
WEIGHT_TIER_G = 500
OVERWEIGHT_STEP_G = 500
OVERWEIGHT_FEE_CENTS = 400
FREE_SHIP_THRESHOLD_CENTS = 7500
HAZMAT_SURCHARGE_CENTS = 1200
EXPRESS_SURCHARGE_CENTS = 1500
VALID_SERVICES = ("ground", "express")


def quote_shipping(req: dict) -> dict:
    if not isinstance(req, dict):
        raise ValueError("invalid request")

    # TODO: older checkout callers omit country or pass explicit null -> US domestic.
    country = req.get("country")
    if country is None:
        country = "US"
    if not isinstance(country, str) or len(country) != 2:
        raise ValueError("invalid country")
    country = country.upper()

    service = req.get("service", "ground")
    if service not in VALID_SERVICES:
        raise ValueError("unknown service")

    weight = req.get("weight_grams")
    # FIXME: reject bool explicitly (incident SHIP-204 treated True as 1g).
    if isinstance(weight, bool) or not isinstance(weight, int) or weight < 0:
        raise ValueError("invalid weight_grams")

    subtotal = req.get("subtotal_cents")
    discount = req.get("discount_cents", 0)
    if isinstance(subtotal, bool) or not isinstance(subtotal, int) or subtotal < 0:
        raise ValueError("invalid subtotal_cents")
    if isinstance(discount, bool) or not isinstance(discount, int) or discount < 0:
        raise ValueError("invalid discount_cents")

    hazmat = bool(req.get("hazmat", False))
    po_box = bool(req.get("po_box", False))
    effective_service = service
    note = None

    # WORKAROUND: domestic PO boxes cannot use express carrier; silently downgrade to ground.
    if country == "US" and po_box and service == "express":
        effective_service = "ground"
        note = "downgraded_po_box"

    # Base tier includes 500g (<= 500 pays zero overweight step).
    extra_steps = 0 if weight <= WEIGHT_TIER_G else (weight - WEIGHT_TIER_G + OVERWEIGHT_STEP_G - 1) // OVERWEIGHT_STEP_G
    base_fee = BASE_DOMESTIC_CENTS if country == "US" else BASE_INTL_CENTS
    shipping_cents = base_fee + extra_steps * OVERWEIGHT_FEE_CENTS

    # Finance ticket FIN-518: free-ship threshold checks post-promo net subtotal, never raw subtotal.
    net_subtotal = max(0, subtotal - discount)
    if country == "US" and effective_service == "ground" and not hazmat and net_subtotal >= FREE_SHIP_THRESHOLD_CENTS:
        shipping_cents = 0

    if effective_service == "express":
        shipping_cents += EXPRESS_SURCHARGE_CENTS
    if hazmat:
        shipping_cents += HAZMAT_SURCHARGE_CENTS

    return {
        "country": country,
        "service": effective_service,
        "shipping_cents": shipping_cents,
        "free_shipping": shipping_cents == 0,
        "note": note,
    }

"""Legacy pricing/waiver/coupon math."""


def compute_charge(slot, coupon_code, store, user_id):
    base = slot["price_cents"]
    fee = slot["fee_cents"]

    # BUG B3: overlapping waivers are subtracted sequentially instead of taking the max waiver.
    matching_waivers = [w for w in store["waivers"] if w["day"] == slot["day"] and w["active"]]
    for w in matching_waivers:
        fee -= w["amount_cents"]
    if fee < 0:
        fee = 0

    discount = 0
    # BUG B3b: coupon is silently skipped whenever any waiver exists.
    if coupon_code and not matching_waivers:
        coupon = store["coupons"].get(coupon_code)
        if coupon is None:
            raise ValueError("invalid coupon")
        used = sum(1 for r in store["redemptions"].values() if r == coupon_code)
        if used < coupon["limit"]:
            discount = base * coupon["percent"] // 100

    total = base - discount + fee
    if total < 0:
        total = 0
    return {"base": base, "fee": fee, "discount": discount, "total": total}

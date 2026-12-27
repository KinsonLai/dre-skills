#!/usr/bin/env python3
"""Run the deterministic multi-fixture, multi-seed naive-vs-DRE ablation and print exact honest numbers."""
from __future__ import annotations

import argparse
import copy
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DRE_CLI = REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py"
ARTIFACTS_DIR = HERE / "artifacts"
SEEDS = (101, 202, 303)
SEEDED_CASES_PER_FIXTURE_PER_SEED = 50

sys.path.insert(0, str(HERE))
from happy_path_tests import run_happy_path as billing_happy  # noqa: E402
from legacy_billing import renew_invoice as billing_legacy  # noqa: E402
from naive_rewrite import renew_invoice as billing_naive  # noqa: E402
from dre_rewrite import renew_invoice as billing_dre  # noqa: E402
from fixtures.shipping.happy_path import run_happy_path as shipping_happy  # noqa: E402
from fixtures.shipping.legacy import quote_shipping as shipping_legacy  # noqa: E402
from fixtures.shipping.naive import quote_shipping as shipping_naive  # noqa: E402
from fixtures.shipping.dre import quote_shipping as shipping_dre  # noqa: E402
from fixtures.inventory.happy_path import run_happy_path as inventory_happy  # noqa: E402
from fixtures.inventory.legacy import allocate_stock as inventory_legacy  # noqa: E402
from fixtures.inventory.naive import allocate_stock as inventory_naive  # noqa: E402
from fixtures.inventory.dre import allocate_stock as inventory_dre  # noqa: E402

BILLING_WITNESSES: list[tuple[str, str, tuple]] = [
    ("R1_half_up_rounding", "half-up proration/tax vs banker's round()", ({"plan": "standard", "seats": 1, "unit_price_cents": 1, "days_in_period": 2, "days_used": 1},)),
    ("R2_volume_inclusive_10", "volume 10% starts at 10 seats (>= 10, not > 10)", ({"plan": "standard", "seats": 10, "unit_price_cents": 1000},)),
    ("R3_legacy20_enterprise_ignored", "enterprise silently ignores LEGACY20", ({"plan": "enterprise", "seats": 5, "unit_price_cents": 1000, "promo": "LEGACY20"},)),
    ("R4_plan_none_default", "explicit plan=None defaults to 'standard'", ({"plan": None, "seats": 2, "unit_price_cents": 1000},)),
    ("R5_reject_bool_as_int", "bool True rejected for seats (not treated as 1)", ({"plan": "standard", "seats": True, "unit_price_cents": 1000},)),
    ("R6_paused_zero_seat_no_late_fee", "paused account (0 seats) pays 0 late fee", ({"plan": "standard", "seats": 0, "unit_price_cents": 1000, "days_late": 10},)),
    ("R7_duplicate_addons_preserved", "duplicate addon lines stay separate for ERP export", ({"plan": "standard", "seats": 1, "unit_price_cents": 1000, "addons": [{"code": "SAML", "qty": 1, "price_cents": 500}, {"code": "SAML", "qty": 2, "price_cents": 500}]},)),
    ("R8_grace_day_3_inclusive", "grace period day 3 inclusive waives 1500c late fee", ({"plan": "standard", "seats": 4, "unit_price_cents": 1000, "days_late": 3},)),
]

SHIPPING_WITNESSES: list[tuple[str, str, tuple]] = [
    ("S1_free_ship_after_promo", "free-ship threshold checks post-promo net subtotal", ({"country": "US", "service": "ground", "weight_grams": 300, "subtotal_cents": 8000, "discount_cents": 1000},)),
    ("S2_weight_tier_inclusive_500", "500g base weight tier is inclusive (<= 500g)", ({"country": "US", "service": "ground", "weight_grams": 500, "subtotal_cents": 3000},)),
    ("S3_hazmat_disables_free_ship", "hazmat never gets free shipping and adds 1200c", ({"country": "US", "service": "ground", "weight_grams": 300, "subtotal_cents": 10000, "hazmat": True},)),
    ("S4_country_none_defaults_us", "explicit country=None defaults to US", ({"country": None, "service": "ground", "weight_grams": 300, "subtotal_cents": 3000},)),
    ("S5_reject_bool_weight", "bool True rejected for weight_grams", ({"country": "US", "service": "ground", "weight_grams": True, "subtotal_cents": 3000},)),
    ("S6_pobox_express_surcharge", "US PO-box express downgrades to ground silently", ({"country": "US", "service": "express", "weight_grams": 300, "subtotal_cents": 3000, "po_box": True},)),
]

INVENTORY_WITNESSES: list[tuple[str, str, tuple]] = [
    ("I1_fifo_tie_break_lot_id", "same-expiry lots tie-break by ascending lot_id", ({"sku": "X", "qty": 3, "today": "2026-06-01", "lots": [{"lot_id": "B", "sku": "X", "available": 10, "expires_at": "2026-07-01"}, {"lot_id": "A", "sku": "X", "available": 3, "expires_at": "2026-07-01"}]},)),
    ("I2_idempotent_reservation_key", "matching request_id returns cached reservation", ({"sku": "X", "qty": 2, "today": "2026-06-01", "request_id": "REQ-9", "lots": [{"lot_id": "L1", "sku": "X", "available": 5, "expires_at": "2026-07-01"}]}, {"REQ-9": {"sku": "X", "qty": 2, "result": {"sku": "X", "allocated": [{"lot_id": "L0", "qty": 2}], "backorder": 0}}})),
    ("I3_zero_qty_noop", "qty=0 is a valid no-op (not an error)", ({"sku": "X", "qty": 0, "today": "2026-06-01", "lots": []},)),
    ("I4_damaged_skipped_unless_allowed", "damaged lots skipped unless allow_damaged=True", ({"sku": "X", "qty": 2, "today": "2026-06-01", "lots": [{"lot_id": "D1", "sku": "X", "available": 5, "expires_at": "2026-07-01", "damaged": True}]},)),
    ("I5_expiry_today_is_expired", "expires_at == today counts as expired (<= today)", ({"sku": "X", "qty": 2, "today": "2026-06-01", "lots": [{"lot_id": "T1", "sku": "X", "available": 5, "expires_at": "2026-06-01"}]},)),
    ("I6_reject_bool_qty", "bool True rejected for qty", ({"sku": "X", "qty": True, "today": "2026-06-01", "lots": []},)),
]


def _call(fn: Callable, args: tuple) -> tuple[str, object]:
    snap = copy.deepcopy(args)
    try:
        res = fn(*args)
    except Exception as exc:  # noqa: BLE001
        return ("error", f"{type(exc).__name__}:{exc}")
    if args != snap:
        return ("mutated", res)
    return ("ok", res)


def _loc(pkg_dir: Path) -> int:
    return sum(
        1
        for p in sorted(pkg_dir.glob("*.py"))
        for ln in p.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    )


def _billing_structured_cases() -> list[tuple[str, tuple]]:
    cases = [(name, args) for name, _d, args in BILLING_WITNESSES]
    for plan in ("standard", "enterprise", None):
        for seats in (0, 1, 9, 10, 15):
            for days_late in (0, 3, 4):
                for promo in (None, "LEGACY20"):
                    cases.append((
                        f"grid_{plan}_{seats}_{days_late}_{promo}",
                        ({"plan": plan, "seats": seats, "unit_price_cents": 1235, "days_in_period": 30, "days_used": 17, "days_late": days_late, "promo": promo},),
                    ))
    cases.extend([
        ("dup_addons_edge", ({"plan": "standard", "seats": 10, "unit_price_cents": 999, "addons": [{"code": "API", "qty": 1, "price_cents": 100}, {"code": "API", "qty": 1, "price_cents": 200}]},)),
        ("bool_price_edge", ({"plan": "standard", "seats": 2, "unit_price_cents": False},)),
        ("bool_late_edge", ({"plan": "standard", "seats": 2, "unit_price_cents": 1000, "days_late": True},)),
        ("half_up_tax_edge", ({"plan": "standard", "seats": 1, "unit_price_cents": 1000, "days_in_period": 1, "days_used": 1},)),
        ("unknown_promo_err", ({"plan": "standard", "seats": 2, "unit_price_cents": 1000, "promo": "BAD"},)),
        ("invalid_plan_err", ({"plan": "pro", "seats": 2, "unit_price_cents": 1000},)),
    ])
    return cases


def _shipping_structured_cases() -> list[tuple[str, tuple]]:
    cases = [(name, args) for name, _d, args in SHIPPING_WITNESSES]
    for country in ("US", "CA", None):
        for service in ("ground", "express"):
            for weight in (499, 500, 501, 1001):
                for hazmat in (False, True):
                    for po_box in (False, True):
                        cases.append((
                            f"ship_{country}_{service}_{weight}_{hazmat}_{po_box}",
                            ({"country": country, "service": service, "weight_grams": weight, "subtotal_cents": 8000, "discount_cents": 1000, "hazmat": hazmat, "po_box": po_box},),
                        ))
    return cases


def _inventory_structured_cases() -> list[tuple[str, tuple]]:
    cases = [(name, args) for name, _d, args in INVENTORY_WITNESSES]
    for qty in (0, 2, 4, 8):
        for allow_damaged in (False, True):
            for exp_a in ("2026-06-01", "2026-06-15", "2026-07-01"):
                for damaged in (False, True):
                    lots = [
                        {"lot_id": "Z2", "sku": "S1", "available": 6, "expires_at": exp_a, "damaged": damaged},
                        {"lot_id": "A1", "sku": "S1", "available": 3, "expires_at": exp_a, "damaged": False},
                    ]
                    cases.append((f"inv_{qty}_{allow_damaged}_{exp_a}_{damaged}", ({"sku": "S1", "qty": qty, "today": "2026-06-01", "allow_damaged": allow_damaged, "lots": lots},)))
    cases.extend([
        ("inv_bool_qty_false", ({"sku": "S1", "qty": False, "today": "2026-06-01", "lots": []},)),
        ("inv_neg_qty", ({"sku": "S1", "qty": -1, "today": "2026-06-01", "lots": []},)),
    ])
    return cases


def _seeded_billing(seed: int) -> list[tuple]:
    rng = random.Random(seed)
    cases = []
    for _ in range(SEEDED_CASES_PER_FIXTURE_PER_SEED):
        days_in = rng.choice((1, 2, 14, 30, 31))
        addons = [{"code": rng.choice(("SAML", "API", "SSO")), "qty": rng.randint(1, 3), "price_cents": rng.choice((100, 250, 500))} for _ in range(rng.randint(0, 3))]
        req = {
            "plan": rng.choice(("standard", "enterprise", None)),
            "seats": rng.choice((0, 1, 5, 9, 10, 12, 25, True)),
            "unit_price_cents": rng.choice((1, 333, 999, 1000, 1235)),
            "days_in_period": days_in,
            "days_used": rng.randint(0, days_in),
            "days_late": rng.choice((0, 2, 3, 4, 10)),
            "promo": rng.choice((None, "LEGACY20")),
            "addons": addons,
        }
        cases.append((req,))
    return cases


def _seeded_shipping(seed: int) -> list[tuple]:
    rng = random.Random(seed)
    cases = []
    for _ in range(SEEDED_CASES_PER_FIXTURE_PER_SEED):
        req = {
            "country": rng.choice(("US", "CA", "GB", None)),
            "service": rng.choice(("ground", "express")),
            "weight_grams": rng.choice((0, 250, 499, 500, 501, 1000, 1200, True)),
            "subtotal_cents": rng.choice((1000, 5000, 7499, 7500, 8000, 12000)),
            "discount_cents": rng.choice((0, 500, 1000, 2000)),
            "hazmat": rng.choice((False, True)),
            "po_box": rng.choice((False, True)),
        }
        cases.append((req,))
    return cases


def _seeded_inventory(seed: int) -> list[tuple]:
    rng = random.Random(seed)
    cases = []
    for idx in range(SEEDED_CASES_PER_FIXTURE_PER_SEED):
        lots = [
            {
                "lot_id": f"{rng.choice(('A', 'B', 'C'))}{j}",
                "sku": "S1",
                "available": rng.randint(0, 6),
                "expires_at": rng.choice(("2026-05-31", "2026-06-01", "2026-06-10", "2026-06-10", "2026-07-01")),
                "damaged": rng.choice((False, True)),
            }
            for j in range(rng.randint(1, 4))
        ]
        qty = rng.choice((0, 1, 3, 5, 10, True))
        req = {"sku": "S1", "qty": qty, "today": "2026-06-01", "allow_damaged": rng.choice((False, True)), "lots": lots}
        res_map = None
        if idx % 5 == 0 and isinstance(qty, int) and not isinstance(qty, bool):
            req["request_id"] = f"R-{idx}"
            res_map = {f"R-{idx}": {"sku": "S1", "qty": qty, "result": {"sku": "S1", "allocated": [{"lot_id": "CACHED", "qty": qty}], "backorder": 0}}}
        cases.append((req, res_map))
    return cases


def _check_firewall(old_dir: Path, new_dir: Path, name: str) -> bool:
    with tempfile.TemporaryDirectory(prefix=f"dre-ab-fw-{name}-") as td:
        work = Path(td)
        shutil.copytree(old_dir, work / old_dir.name)
        shutil.copytree(new_dir, work / new_dir.name)
        subprocess.run(
            [sys.executable, str(DRE_CLI), "init", "--name", f"ab-{name}", "--tier", "lite", "--old-core", old_dir.name, "--new-core", new_dir.name, "--forbidden-module", old_dir.name],
            cwd=str(work), check=True, capture_output=True, text=True,
        )
        cp = subprocess.run([sys.executable, str(DRE_CLI), "firewall"], cwd=str(work), capture_output=True, text=True)
        return cp.returncode == 0


def _run_negative_control(src_root: Path, rel_target: str, old_text: str, new_text: str, check_code: str, failing_rule: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="dre-ablation-nc-") as td:
        tmp = Path(td) / "ab"
        shutil.copytree(src_root, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "artifacts"))
        clean = subprocess.run([sys.executable, "-c", check_code], cwd=str(tmp), capture_output=True, text=True)
        target = tmp / rel_target
        orig = target.read_text(encoding="utf-8")
        mutated = orig.replace(old_text, new_text, 1)
        assert mutated != orig, f"mutation did not apply to {rel_target}"
        target.write_text(mutated, encoding="utf-8")
        mut = subprocess.run([sys.executable, "-c", check_code], cwd=str(tmp), capture_output=True, text=True)
    return {
        "mutation_detected": clean.returncode == 0 and mut.returncode != 0,
        "baseline_exit_code": clean.returncode,
        "mutated_exit_code": mut.returncode,
        "failing_rule": failing_rule,
    }


def _evaluate_fixture(spec: dict) -> dict:
    hp_leg = spec["happy"](spec["legacy"])
    hp_nav = spec["happy"](spec["naive"])
    hp_dre = spec["happy"](spec["dre"])

    def _eval_cand(cand_fn: Callable) -> tuple[list[dict], int, int, dict[str, int]]:
        rules = []
        for rule_id, desc, args in spec["witnesses"]:
            exp = _call(spec["legacy"], args)
            act = _call(cand_fn, args)
            rules.append({
                "rule": rule_id,
                "description": desc,
                "matched": exp == act,
                "legacy": exp[0] if exp[0] != "ok" else exp[1],
                "candidate": act[0] if act[0] != "ok" else act[1],
            })
        grid = spec["structured"]()
        grid_mm = sum(1 for _n, args in grid if _call(spec["legacy"], args) != _call(cand_fn, args))
        by_seed = {}
        for seed in SEEDS:
            scases = spec["seeded"](seed)
            by_seed[str(seed)] = sum(1 for args in scases if _call(spec["legacy"], args) != _call(cand_fn, args))
        return rules, len(grid), grid_mm, by_seed

    n_rules, n_grid, n_mm, n_seed = _eval_cand(spec["naive"])
    d_rules, _n_grid2, d_mm, d_seed = _eval_cand(spec["dre"])
    n_broken = [r["rule"] for r in n_rules if not r["matched"]]
    d_broken = [r["rule"] for r in d_rules if not r["matched"]]
    fw_ok = _check_firewall(spec["old_dir"], spec["new_dir"], spec["name"])
    nc = _run_negative_control(*spec["nc"])
    loc_l, loc_n, loc_d = _loc(spec["old_dir"]), _loc(spec["naive_dir"]), _loc(spec["new_dir"])

    assert hp_leg["passed"] == hp_nav["passed"] == hp_dre["passed"] == hp_leg["total"], spec["name"]
    assert not d_broken and d_mm == 0 and all(v == 0 for v in d_seed.values()) and fw_ok and nc["mutation_detected"], spec["name"]

    return {
        "name": spec["name"],
        "hidden_rules_total": len(spec["witnesses"]),
        "differential_cases_total": n_grid,
        "seeded_cases_per_seed": SEEDED_CASES_PER_FIXTURE_PER_SEED,
        "happy_path": {"legacy": hp_leg["passed"], "naive": hp_nav["passed"], "dre": hp_dre["passed"], "total": hp_leg["total"]},
        "naive_rewrite": {
            "silent_regressions_shipped_without_dre": len(n_broken),
            "regressions_caught_by_dre_oracle": len(n_broken),
            "broken_rules": n_broken,
            "differential_mismatches": n_mm,
            "seeded_mismatches_by_seed": n_seed,
            "loc": loc_n,
        },
        "dre_rewrite": {
            "silent_regressions_shipped": len(d_broken),
            "broken_rules": d_broken,
            "differential_mismatches": d_mm,
            "seeded_mismatches_by_seed": d_seed,
            "firewall_clean": fw_ok,
            "negative_control": nc,
            "loc": loc_d,
        },
        "legacy_loc": loc_l,
        "rule_breakdown_naive": n_rules,
    }


def _fixture_specs() -> list[dict]:
    return [
        {
            "name": "billing",
            "old_dir": HERE / "legacy_billing",
            "naive_dir": HERE / "naive_rewrite",
            "new_dir": HERE / "dre_rewrite",
            "legacy": billing_legacy, "naive": billing_naive, "dre": billing_dre,
            "happy": billing_happy, "witnesses": BILLING_WITNESSES,
            "structured": _billing_structured_cases, "seeded": _seeded_billing,
            "nc": (
                HERE, "dre_rewrite/__init__.py", "inv.days_late <= GRACE_DAYS", "inv.days_late < GRACE_DAYS",
                "import sys; sys.path.insert(0, '.')\n"
                "from legacy_billing import renew_invoice as o\n"
                "from dre_rewrite import renew_invoice as n\n"
                "r = {'plan': 'standard', 'seats': 4, 'unit_price_cents': 1000, 'days_late': 3}\n"
                "assert o(r) == n(r)\n",
                "R8_grace_day_3_inclusive",
            ),
        },
        {
            "name": "shipping",
            "old_dir": HERE / "fixtures" / "shipping" / "legacy",
            "naive_dir": HERE / "fixtures" / "shipping" / "naive",
            "new_dir": HERE / "fixtures" / "shipping" / "dre",
            "legacy": shipping_legacy, "naive": shipping_naive, "dre": shipping_dre,
            "happy": shipping_happy, "witnesses": SHIPPING_WITNESSES,
            "structured": _shipping_structured_cases, "seeded": _seeded_shipping,
            "nc": (
                HERE / "fixtures" / "shipping", "dre/__init__.py", "WEIGHT_TIER_G = 500", "WEIGHT_TIER_G = 499",
                "import sys; sys.path.insert(0, '.')\n"
                "from legacy import quote_shipping as o\n"
                "from dre import quote_shipping as n\n"
                "r = {'country': 'US', 'service': 'ground', 'weight_grams': 500, 'subtotal_cents': 3000}\n"
                "assert o(r) == n(r)\n",
                "S2_weight_tier_inclusive_500",
            ),
        },
        {
            "name": "inventory",
            "old_dir": HERE / "fixtures" / "inventory" / "legacy",
            "naive_dir": HERE / "fixtures" / "inventory" / "naive",
            "new_dir": HERE / "fixtures" / "inventory" / "dre",
            "legacy": inventory_legacy, "naive": inventory_naive, "dre": inventory_dre,
            "happy": inventory_happy, "witnesses": INVENTORY_WITNESSES,
            "structured": _inventory_structured_cases, "seeded": _seeded_inventory,
            "nc": (
                HERE / "fixtures" / "inventory", "dre/__init__.py", "expires_at <= today", "expires_at < today",
                "import sys; sys.path.insert(0, '.')\n"
                "from legacy import allocate_stock as o\n"
                "from dre import allocate_stock as n\n"
                "r = {'sku': 'X', 'qty': 2, 'today': '2026-06-01', 'lots': [{'lot_id': 'T1', 'sku': 'X', 'available': 5, 'expires_at': '2026-06-01'}]}\n"
                "assert o(r) == n(r)\n",
                "I5_expiry_today_is_expired",
            ),
        },
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export-artifacts", action="store_true")
    args = ap.parse_args()

    results = [_evaluate_fixture(spec) for spec in _fixture_specs()]
    billing = results[0]
    seed_keys = [str(s) for s in SEEDS]
    naive_by_seed = {sk: sum(f["naive_rewrite"]["seeded_mismatches_by_seed"][sk] for f in results) for sk in seed_keys}
    dre_by_seed = {sk: sum(f["dre_rewrite"]["seeded_mismatches_by_seed"][sk] for f in results) for sk in seed_keys}

    aggregate = {
        "fixtures_total": len(results),
        "seeds": list(SEEDS),
        "hidden_rules_total": sum(f["hidden_rules_total"] for f in results),
        "structured_cases_total": sum(f["differential_cases_total"] for f in results),
        "seeded_cases_per_seed_total": len(results) * SEEDED_CASES_PER_FIXTURE_PER_SEED,
        "seeded_cases_total": len(results) * SEEDED_CASES_PER_FIXTURE_PER_SEED * len(SEEDS),
        "happy_path_total": sum(f["happy_path"]["total"] for f in results),
        "naive_silent_regressions": sum(f["naive_rewrite"]["silent_regressions_shipped_without_dre"] for f in results),
        "naive_caught_by_dre": sum(f["naive_rewrite"]["regressions_caught_by_dre_oracle"] for f in results),
        "dre_silent_regressions": sum(f["dre_rewrite"]["silent_regressions_shipped"] for f in results),
        "naive_structured_mismatches": sum(f["naive_rewrite"]["differential_mismatches"] for f in results),
        "dre_structured_mismatches": sum(f["dre_rewrite"]["differential_mismatches"] for f in results),
        "naive_seeded_mismatches_by_seed": naive_by_seed,
        "dre_seeded_mismatches_by_seed": dre_by_seed,
        "naive_seeded_mismatches_total": sum(naive_by_seed.values()),
        "dre_seeded_mismatches_total": sum(dre_by_seed.values()),
        "all_firewalls_clean": all(f["dre_rewrite"]["firewall_clean"] for f in results),
        "all_negative_controls_detected": all(f["dre_rewrite"]["negative_control"]["mutation_detected"] for f in results),
        "loc_totals": {
            "legacy": sum(f["legacy_loc"] for f in results),
            "naive": sum(f["naive_rewrite"]["loc"] for f in results),
            "dre": sum(f["dre_rewrite"]["loc"] for f in results),
        },
    }

    report = {
        "kind": "deterministic-controlled-fixture-ablation",
        "caveat": "Committed deterministic fixtures across 3 domains and 3 RNG seeds (zero API keys), not a randomized multi-model LLM trial.",
        "fixtures_total": len(results),
        "seeds": list(SEEDS),
        # Preserve top-level billing summary keys for backwards compatibility.
        "hidden_rules_total": billing["hidden_rules_total"],
        "differential_cases_total": billing["differential_cases_total"],
        "happy_path": billing["happy_path"],
        "naive_rewrite": billing["naive_rewrite"],
        "dre_rewrite": billing["dre_rewrite"],
        "legacy_loc": billing["legacy_loc"],
        "rule_breakdown_naive": billing["rule_breakdown_naive"],
        "aggregate": aggregate,
        "fixtures": results,
    }

    if args.export_artifacts:
        ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        (ARTIFACTS_DIR / "ablation-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("=== DRE Multi-Fixture, Multi-Seed Ablation: Naive Clean Rewrite vs DRE ===")
    print("Method:          deterministic controlled fixture ablation (no API keys; NOT a multi-model LLM trial)")
    print(f"Fixtures/Seeds:  {aggregate['fixtures_total']} domains x {len(SEEDS)} seeds ({list(SEEDS)}) | {aggregate['hidden_rules_total']} hidden rules")
    for f in results:
        nr, dr = f["naive_rewrite"], f["dre_rewrite"]
        hp = f["happy_path"]
        seed_str = ", ".join(f"{sk}:{nr['seeded_mismatches_by_seed'][sk]}" for sk in seed_keys)
        print(
            f"  [{f['name']}] happy={hp['legacy']}/{hp['total']} | "
            f"naive={nr['silent_regressions_shipped_without_dre']}/{f['hidden_rules_total']} ({nr['differential_mismatches']}/{f['differential_cases_total']} grid; seeds {seed_str}; LOC={nr['loc']}) | "
            f"dre={dr['silent_regressions_shipped']}/{f['hidden_rules_total']} (0/{f['differential_cases_total']}; fw={'PASS' if dr['firewall_clean'] else 'FAIL'}; nc={dr['negative_control']['baseline_exit_code']}->{dr['negative_control']['mutated_exit_code']}; LOC={dr['loc']})"
        )
    print(
        f"Aggregate:       happy={aggregate['happy_path_total']}/{aggregate['happy_path_total']} all | "
        f"naive={aggregate['naive_silent_regressions']}/{aggregate['hidden_rules_total']} silent regressions "
        f"({aggregate['naive_structured_mismatches']}/{aggregate['structured_cases_total']} grid, "
        f"{aggregate['naive_seeded_mismatches_total']}/{aggregate['seeded_cases_total']} seeded) | "
        f"dre={aggregate['dre_silent_regressions']}/{aggregate['hidden_rules_total']} "
        f"(0/{aggregate['structured_cases_total']} grid, 0/{aggregate['seeded_cases_total']} seeded) | "
        f"LOC legacy={aggregate['loc_totals']['legacy']} naive={aggregate['loc_totals']['naive']} dre={aggregate['loc_totals']['dre']}"
    )
    print(f"Billing summary: legacy={billing['happy_path']['legacy']}/4 | naive={billing['happy_path']['naive']}/4 | dre={billing['happy_path']['dre']}/4 | {billing['naive_rewrite']['silent_regressions_shipped_without_dre']}/8 silent regressions shipped | 0/8 regressions (0/{billing['differential_cases_total']} diff mismatches) | firewall=PASS | neg-ctrl=0->1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

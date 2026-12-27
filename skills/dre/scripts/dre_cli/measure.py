"""Interleaved benchmark (bootstrap 95% CI), structure metrics, and extension drill evaluation."""
from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
from pathlib import Path
from typing import Any

from .common import (
    COST_FIELDS,
    DRE_DIR,
    CommandSafetyError,
    find_root,
    load_config,
    now_iso,
    parse_last_json,
    print_teaching_error,
    read_json,
    run_cmd,
    sha256_file,
    write_json,
)


def _percentile(sorted_vals: list[float], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _render_variant_cmd(cmd_tpl: Any, val: str) -> Any:
    if isinstance(cmd_tpl, list):
        return [str(x).replace("{variant}", str(val)) for x in cmd_tpl]
    return str(cmd_tpl).replace("{variant}", str(val))


def _classify_boot_metric(
    spec: dict[str, Any],
    old_vals: list[float],
    new_vals: list[float],
    min_imp: float,
    max_reg: float,
    resamples: int,
    brng: random.Random,
) -> tuple[dict[str, Any], str]:
    direction = spec.get("direction", "lower")
    primary = bool(spec.get("primary", False))
    med_old = statistics.median(old_vals)
    med_new = statistics.median(new_vals)
    if med_old <= 0 or med_new <= 0:
        ratio = ci_lo = ci_hi = float("inf")
    else:
        ratio = (med_new / med_old) if direction == "lower" else (med_old / med_new)
        n_o, n_n = len(old_vals), len(new_vals)
        boot = []
        for _ in range(resamples):
            bo = statistics.median(old_vals[brng.randrange(n_o)] for _ in range(n_o))
            bn = statistics.median(new_vals[brng.randrange(n_n)] for _ in range(n_n))
            if bo > 0 and bn > 0:
                boot.append((bn / bo) if direction == "lower" else (bo / bn))
        boot.sort()
        ci_lo = _percentile(boot, 0.025)
        ci_hi = _percentile(boot, 0.975)

    if min(ratio, ci_lo) > 1.0 + max_reg:
        cls = "worse"
    elif ratio <= 1.0 - min_imp and ci_hi < 1.0:
        cls = "faster"
    else:
        cls = "inconclusive"
    entry = {
        "direction": direction,
        "primary": primary,
        "median_old": med_old,
        "median_new": med_new,
        "ratio_better_below_1": ratio,
        "ci95_low": ci_lo,
        "ci95_high": ci_hi,
        "classification": cls,
        "samples_old": old_vals,
        "samples_new": new_vals,
    }
    return entry, cls


def run_benchmark(root: Path, *, allow_shell: bool = False) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "benchmark.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        raise RuntimeError("benchmark.json is still an unconfigured starter template (configured: false)")
    cmd_tpl = plan["command"]
    entry_shell = bool(plan.get("shell", False))
    variants = plan["variants"]
    samples = int(plan.get("samples", 9))
    warmups = int(plan.get("warmups", 1))
    timeout = int(plan.get("timeout", 180))
    seed = int(plan.get("seed", 42))
    resamples = int(plan.get("resamples", 2000))
    min_imp = float(plan.get("min_improvement", 0.10))
    max_reg = float(plan.get("max_regression", 0.05))
    min_primary = int(plan.get("min_improved_primary", 1))
    metrics_spec = plan["metrics"]
    shell_used_any = False

    def _exec(variant: str) -> dict[str, float]:
        nonlocal shell_used_any
        cp, used_sh = run_cmd(_render_variant_cmd(cmd_tpl, variants[variant]), root, timeout=timeout, allow_shell=allow_shell, entry_shell=entry_shell)
        shell_used_any = shell_used_any or used_sh
        if cp.returncode != 0:
            raise RuntimeError(f"benchmark failed for {variant} (exit={cp.returncode}): {cp.stderr.strip()}")
        parsed = parse_last_json(cp.stdout)
        return {k: float(parsed[k]) for k in metrics_spec}

    for _ in range(warmups):
        _exec("old")
        _exec("new")
    rng = random.Random(seed)
    raw: dict[str, list[dict[str, float]]] = {"old": [], "new": []}
    for _ in range(samples):
        for v in (["old", "new"] if rng.random() < 0.5 else ["new", "old"]):
            raw[v].append(_exec(v))

    brng = random.Random(seed + 1)
    metric_results: dict[str, Any] = {}
    faster_primaries = 0
    any_worse = False
    for name, spec in metrics_spec.items():
        entry, cls = _classify_boot_metric(
            spec,
            [r[name] for r in raw["old"]],
            [r[name] for r in raw["new"]],
            min_imp,
            max_reg,
            resamples,
            brng,
        )
        metric_results[name] = entry
        if cls == "worse":
            any_worse = True
        elif cls == "faster" and entry["primary"]:
            faster_primaries += 1

    passed = (not any_worse) and (faster_primaries >= min_primary)
    res = {
        "passed": passed,
        "verdict": "faster" if passed else "not_proven",
        "shell_used": shell_used_any,
        "starter": bool(plan.get("starter", False)),
        "samples": samples,
        "warmups": warmups,
        "seed": seed,
        "resamples": resamples,
        "plan_sha256": sha256_file(plan_path),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "timestamp": now_iso(),
        "metrics": metric_results,
    }
    write_json(root / DRE_DIR / "benchmark-result.json", res)
    return passed, res


def cmd_bench(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    try:
        passed, res = run_benchmark(root, allow_shell=args.allow_shell)
    except (CommandSafetyError, RuntimeError) as exc:
        print_teaching_error(str(exc), "benchmark requires a working argv command returning JSON metrics for both variants.", "configure .dre/benchmark.json (or check .dre/starter/bench.*).")
        return 2
    for name, m in res["metrics"].items():
        print(f"  {name}: {m['median_old']:.4f} -> {m['median_new']:.4f}  R={m['ratio_better_below_1']:.3f}  CI95=[{m['ci95_low']:.3f}, {m['ci95_high']:.3f}]  {m['classification']}")
    print(f"BENCH {'PASS' if passed else 'FAIL'}: verdict={res['verdict']}")
    return 0 if passed else 1


def run_structure(root: Path, *, allow_shell: bool = False) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "structure.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        raise RuntimeError("structure.json is still an unconfigured starter template (configured: false)")
    cmd_tpl = plan["command"]
    entry_shell = bool(plan.get("shell", False))
    variants = plan["variants"]
    timeout = int(plan.get("timeout", 180))
    min_imp = float(plan.get("min_improvement", 0.05))
    max_reg = float(plan.get("max_regression", 0.05))
    min_primary = int(plan.get("min_improved_primary", 2))
    metrics_spec = plan["metrics"]
    shell_used_any = False
    vals = {}
    for v in ("old", "new"):
        cp, used_sh = run_cmd(_render_variant_cmd(cmd_tpl, variants[v]), root, timeout=timeout, allow_shell=allow_shell, entry_shell=entry_shell)
        shell_used_any = shell_used_any or used_sh
        if cp.returncode != 0:
            raise RuntimeError(f"structure failed for {v}: {cp.stderr.strip()}")
        vals[v] = parse_last_json(cp.stdout)

    metric_results = {}
    improved_primaries = 0
    any_worse = False
    for name, spec in metrics_spec.items():
        direction = spec.get("direction", "lower")
        primary = bool(spec.get("primary", False))
        old_v, new_v = float(vals["old"][name]), float(vals["new"][name])
        if old_v == 0 and new_v == 0:
            ratio = 1.0
        elif direction == "lower":
            ratio = (new_v / old_v) if old_v > 0 else float("inf")
        else:
            ratio = (old_v / new_v) if new_v > 0 else float("inf")
        if ratio > 1.0 + max_reg:
            cls = "worse"
            any_worse = True
        elif ratio <= 1.0 - min_imp:
            cls = "improved"
            if primary:
                improved_primaries += 1
        else:
            cls = "unchanged"
        metric_results[name] = {"direction": direction, "primary": primary, "old": old_v, "new": new_v, "ratio_better_below_1": ratio, "classification": cls}
    passed = (not any_worse) and (improved_primaries >= min_primary)
    res = {"passed": passed, "shell_used": shell_used_any, "starter": bool(plan.get("starter", False)), "plan_sha256": sha256_file(plan_path), "timestamp": now_iso(), "metrics": metric_results}
    write_json(root / DRE_DIR / "structure-result.json", res)
    return passed, res


def cmd_structure(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    try:
        passed, res = run_structure(root, allow_shell=args.allow_shell)
    except (CommandSafetyError, RuntimeError) as exc:
        print_teaching_error(str(exc), "structure metrics must apply identical counting rules to old and new.", "configure .dre/structure.json (or check .dre/starter/metrics.*).")
        return 2
    for name, m in res["metrics"].items():
        print(f"  {name}: {m['old']:.0f} -> {m['new']:.0f}  R={m['ratio_better_below_1']:.3f}  {m['classification']}")
    print(f"STRUCTURE {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


def _burden(cost: dict[str, Any]) -> float:
    return (
        4.0 * float(cost["modules_touched"])
        + 3.0 * float(cost["core_files_touched"])
        + 2.0 * float(cost["public_changes"])
        + float(cost["files_touched"])
        + float(cost["loc_changed"]) / 100.0
    )


def eval_extension(root: Path, cfg: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    plan_path = root / DRE_DIR / "extension.json"
    plan = read_json(plan_path)
    if plan.get("configured") is False:
        return False, {"passed": False, "min_drills": int(plan.get("min_drills", 1)), "blockers": ["extension.json is still an unconfigured starter template"], "drills": []}
    min_drills = int(plan.get("min_drills", 1))
    drills = plan.get("drills") or []
    verifier = cfg["owners"]["verifier"]
    blockers: list[str] = []
    evaluated = []
    if len(drills) < min_drills:
        blockers.append(f"need >= {min_drills} extension drill(s), got {len(drills)}")
    for d in drills:
        did = d.get("id", "unknown")
        old_c, new_c = d["old"], d["new"]
        d_errs = []
        strictly_lower = False
        for field in COST_FIELDS:
            ov, nv = float(old_c[field]), float(new_c[field])
            if ov < 0 or nv < 0:
                d_errs.append(f"{did}: negative {field}")
            if nv > ov:
                d_errs.append(f"{did}: {field} increased ({ov} -> {nv})")
            elif nv < ov:
                strictly_lower = True
        if not strictly_lower:
            d_errs.append(f"{did}: no cost field strictly decreased")
        if d.get("verified_by") != verifier:
            d_errs.append(f"{did}: verified_by={d.get('verified_by')!r} != owners.verifier={verifier!r}")
        ev = d.get("evidence", "")
        ev_path = root / ev if ev else None
        if not ev or not ev_path or not ev_path.is_file() or ev_path.stat().st_size == 0:
            d_errs.append(f"{did}: missing or empty evidence file {ev!r}")
        blockers.extend(d_errs)
        evaluated.append({"id": did, "feature": d.get("feature", ""), "old": old_c, "new": new_c, "burden_old": round(_burden(old_c), 2), "burden_new": round(_burden(new_c), 2), "evidence": ev, "passed": not d_errs})
    passed = not blockers
    res = {"passed": passed, "min_drills": min_drills, "blockers": blockers, "plan_sha256": sha256_file(plan_path), "timestamp": now_iso(), "drills": evaluated}
    write_json(root / DRE_DIR / "extension-result.json", res)
    return passed, res


def cmd_extension(args: argparse.Namespace) -> int:
    root = find_root(args.root)
    cfg = load_config(root)
    passed, res = eval_extension(root, cfg)
    for d in res["drills"]:
        print(f"  {d['id']}: burden {d['burden_old']} -> {d['burden_new']}  {'PASS' if d['passed'] else 'FAIL'}")
    for b in res["blockers"]:
        print(f"  blocker: {b}")
    print(f"EXTENSION {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1

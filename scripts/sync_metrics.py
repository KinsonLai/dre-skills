#!/usr/bin/env python3
"""Generate and verify every cited metric across docs and SVGs from committed JSON artifacts.

Zero third-party dependencies (Python 3.10+ stdlib only).

Usage:
  python3 scripts/sync_metrics.py          # regenerate SVGs, mirror docs/assets/, sync metrics in docs
  python3 scripts/sync_metrics.py --check  # fail (exit 1) on any metric drift or stale value
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _load(rel: str, root: Path = ROOT) -> dict[str, Any]:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _pct(old: float, new: float) -> str:
    return f"{(new - old) / old * 100.0:.1f}%"


def _spct(old: float, new: float) -> str:
    return f"{(new - old) / old * 100.0:+.1f}%"


def load_metrics(root: Path = ROOT) -> dict[str, Any]:
    cli_proof = _load("case-studies/dre-cli-rescue/artifacts/proof-summary.json", root)
    cli_diff = _load("case-studies/dre-cli-rescue/artifacts/differential-report.json", root)
    cli_struct = _load("case-studies/dre-cli-rescue/artifacts/structure-report.json", root)
    cli_bench = _load("case-studies/dre-cli-rescue/artifacts/bench-report.json", root)
    cli_ext = _load("case-studies/dre-cli-rescue/artifacts/extension-report.json", root)

    bk_proof = _load("case-studies/booking-ledger-rescue/artifacts/proof-summary.json", root)
    bk_diff = _load("case-studies/booking-ledger-rescue/artifacts/differential-report.json", root)
    bk_find = _load("case-studies/booking-ledger-rescue/artifacts/findings-report.json", root)
    bk_struct = _load("case-studies/booking-ledger-rescue/artifacts/structure-report.json", root)
    bk_bench = _load("case-studies/booking-ledger-rescue/artifacts/bench-report.json", root)
    bk_ext = _load("case-studies/booking-ledger-rescue/artifacts/extension-report.json", root)

    ab = _load("case-studies/naive-vs-dre-ablation/artifacts/ablation-report.json", root)
    demo = _load("demo/artifacts/demo-summary.json", root)

    cb, ca = cli_struct["raw_before"], cli_struct["raw_after"]
    cp50 = cli_bench["metrics"]["p50_ms"]
    ce = cli_ext["drills"][0]
    cscope = cli_ext["scope_lines"]

    bp50 = bk_bench["metrics"]["p50_ms"]
    bl = bk_struct["metrics"]["core_loc"]
    bc = bk_struct["metrics"]["core_complexity"]
    bmf = bk_struct["metrics"]["max_function_lines"]
    be = bk_ext["drills"][0]

    dp50, dp95 = demo["speed"]["p50_ms"], demo["speed"]["p95_ms"]
    dloc, dcpx = demo["structure"]["core_loc"], demo["structure"]["core_complexity"]
    de = demo["extension"]
    dnc = demo["negative_control"]

    agg = ab["aggregate"]
    fix_map = {f["name"]: f for f in ab["fixtures"]}
    bill, ship, inv = fix_map["billing"], fix_map["shipping"], fix_map["inventory"]

    return {
        # dre-cli-rescue
        "cli_sha16": cli_proof["before_sha256"][:16],
        "cli_sha8": cli_proof["before_sha256"][:8],
        "cli_bundle16": cli_proof["bundle_sha256"][:16],
        "cli_files_after": ca["file_count"],
        "cli_diff_total": cli_diff["total_cases"],
        "cli_diff_preserve": cli_diff["matched_preserve"],
        "cli_diff_approved": cli_diff["approved_change_total"],
        "cli_diff_unexplained": len(cli_diff["unexplained_diffs"]),
        "cli_max_file_old": f"{cb['max_file_lines']:,}",
        "cli_max_file_old_raw": str(cb["max_file_lines"]),
        "cli_max_file_new": str(ca["max_file_lines"]),
        "cli_max_file_pct": _pct(cb["max_file_lines"], ca["max_file_lines"]),
        "cli_max_fn_old": str(cb["max_function_lines"]),
        "cli_max_fn_new": str(ca["max_function_lines"]),
        "cli_max_fn_pct": _pct(cb["max_function_lines"], ca["max_function_lines"]),
        "cli_nest_old": str(cb["max_nesting"]),
        "cli_nest_new": str(ca["max_nesting"]),
        "cli_nest_pct": _pct(cb["max_nesting"], ca["max_nesting"]),
        "cli_br_old": str(cb["max_function_branches"]),
        "cli_br_new": str(ca["max_function_branches"]),
        "cli_br_pct": _pct(cb["max_function_branches"], ca["max_function_branches"]),
        "cli_loc_old": f"{cb['core_loc']:,}",
        "cli_loc_old_raw": str(cb["core_loc"]),
        "cli_loc_new": f"{ca['core_loc']:,}",
        "cli_loc_new_raw": str(ca["core_loc"]),
        "cli_loc_pct": _spct(cb["core_loc"], ca["core_loc"]),
        "cli_tpl_old": f"{cb['total_non_empty_with_templates']:,}",
        "cli_tpl_new": f"{ca['total_non_empty_with_templates']:,}",
        "cli_cpx_old": str(cb["core_complexity"]),
        "cli_cpx_new": str(ca["core_complexity"]),
        "cli_cpx_pct": _spct(cb["core_complexity"], ca["core_complexity"]),
        "cli_p50_old": f"{cp50['median_old']:.2f}",
        "cli_p50_new": f"{cp50['median_new']:.2f}",
        "cli_p50_old_1": f"{cp50['median_old']:.1f}",
        "cli_p50_new_1": f"{cp50['median_new']:.1f}",
        "cli_p50_r": f"{cp50['ratio_better_below_1']:.3f}",
        "cli_p50_lo": f"{cp50['ci95_low']:.3f}",
        "cli_p50_hi": f"{cp50['ci95_high']:.3f}",
        "cli_p50_cls": cp50["classification"],
        "cli_p50_samples": len(cp50["samples_old"]),
        "cli_ext_old_loc": str(ce["old"]["loc_changed"]),
        "cli_ext_new_loc": str(ce["new"]["loc_changed"]),
        "cli_ext_old_burden": f"{ce['burden_old']:.2f}",
        "cli_ext_new_burden": f"{ce['burden_new']:.2f}",
        "cli_scope_before": f"{cscope['before']:,}",
        "cli_scope_after": str(cscope["after"]),
        "cli_scope_pct": _pct(cscope["before"], cscope["after"]),
        "cli_verdict": cli_proof["verdict"].upper(),
        # booking-ledger-rescue
        "bk_files": bk_proof["scan_summary"]["files_scanned"],
        "bk_lines": bk_proof["scan_summary"]["non_empty_lines"],
        "bk_markers": bk_proof["scan_summary"]["marker_count"],
        "bk_diff_total": bk_diff["total_cases"],
        "bk_diff_match": bk_diff["matched_preserve"],
        "bk_diff_fix": bk_diff["approved_change_total"],
        "bk_diff_unexplained": len(bk_diff["unexplained_diffs"]),
        "bk_bugs": bk_find["findings_reproduced"],
        "bk_loc_old": str(int(bl["old"])),
        "bk_loc_new": str(int(bl["new"])),
        "bk_loc_pct": _spct(bl["old"], bl["new"]),
        "bk_cpx_old": str(int(bc["old"])),
        "bk_cpx_new": str(int(bc["new"])),
        "bk_cpx_pct": _spct(bc["old"], bc["new"]),
        "bk_mfn_old": str(int(bmf["old"])),
        "bk_mfn_new": str(int(bmf["new"])),
        "bk_mfn_pct": _spct(bmf["old"], bmf["new"]),
        "bk_p50_old": f"{bp50['median_old']:.4f}",
        "bk_p50_new": f"{bp50['median_new']:.4f}",
        "bk_p50_r": f"{bp50['ratio_better_below_1']:.3f}",
        "bk_p50_r2": f"{bp50['ratio_better_below_1']:.2f}",
        "bk_p50_lo": f"{bp50['ci95_low']:.3f}",
        "bk_p50_hi": f"{bp50['ci95_high']:.3f}",
        "bk_p50_cls": bp50["classification"],
        "bk_ext_old_f": str(be["old"]["files_touched"]),
        "bk_ext_old_l": str(be["old"]["loc_changed"]),
        "bk_ext_new_f": str(be["new"]["files_touched"]),
        "bk_ext_new_l": str(be["new"]["loc_changed"]),
        "bk_ext_old_b": f"{be['burden_old']:.2f}",
        "bk_ext_new_b": f"{be['burden_new']:.2f}",
        "bk_verdict": bk_proof["verdict"].upper(),
        # demo
        "demo_scan": demo["scan_summary"],
        "demo_cases": demo["differential_cases"],
        "demo_py": demo["environment"].get("python", "3.12"),
        "demo_bundle16": demo["bundle_sha256"][:16],
        "demo_nc_cases": ", ".join(dnc["failing_cases"]),
        "demo_p50_old": f"{dp50['median_old']:.4f}",
        "demo_p50_new": f"{dp50['median_new']:.4f}",
        "demo_p50_old_2": f"{dp50['median_old']:.2f}",
        "demo_p50_new_2": f"{dp50['median_new']:.2f}",
        "demo_p50_r": f"{dp50['ratio_better_below_1']:.3f}",
        "demo_p50_lo": f"{dp50['ci95_low']:.3f}",
        "demo_p50_hi": f"{dp50['ci95_high']:.3f}",
        "demo_p95_old": f"{dp95['median_old']:.4f}",
        "demo_p95_new": f"{dp95['median_new']:.4f}",
        "demo_p95_r": f"{dp95['ratio_better_below_1']:.3f}",
        "demo_p95_lo": f"{dp95['ci95_low']:.3f}",
        "demo_p95_hi": f"{dp95['ci95_high']:.3f}",
        "demo_loc_old": str(int(dloc["old"])),
        "demo_loc_new": str(int(dloc["new"])),
        "demo_loc_pct": _pct(dloc["old"], dloc["new"]),
        "demo_cpx_old": str(int(dcpx["old"])),
        "demo_cpx_new": str(int(dcpx["new"])),
        "demo_cpx_pct": _pct(dcpx["old"], dcpx["new"]),
        "demo_ext_old_f": str(de["old_files"]),
        "demo_ext_old_l": str(de["old_lines"]),
        "demo_ext_old_b": f"{de['burden_old']:.2f}",
        "demo_ext_new_f": str(de["new_files"]),
        "demo_ext_new_l": str(de["new_lines"]),
        "demo_ext_new_b": f"{de['burden_new']:.2f}",
        "demo_verdict": demo["verdict"],
        # multi-fixture, multi-seed ablation
        "ab_fixtures": agg["fixtures_total"],
        "ab_seeds": ", ".join(str(s) for s in agg["seeds"]),
        "ab_rules": agg["hidden_rules_total"],
        "ab_grid_total": agg["structured_cases_total"],
        "ab_seeded_total": agg["seeded_cases_total"],
        "ab_happy_total": agg["happy_path_total"],
        "ab_naive_reg": agg["naive_silent_regressions"],
        "ab_naive_grid_mm": agg["naive_structured_mismatches"],
        "ab_naive_seed_mm": agg["naive_seeded_mismatches_total"],
        "ab_dre_reg": agg["dre_silent_regressions"],
        "ab_loc_leg": agg["loc_totals"]["legacy"],
        "ab_loc_nav": agg["loc_totals"]["naive"],
        "ab_loc_dre": agg["loc_totals"]["dre"],
        "ab_bill_grid_mm": bill["naive_rewrite"]["differential_mismatches"],
        "ab_bill_grid_tot": bill["differential_cases_total"],
        "ab_bill_reg": bill["naive_rewrite"]["silent_regressions_shipped_without_dre"],
        "ab_bill_rules": bill["hidden_rules_total"],
        "ab_bill_loc_leg": bill["legacy_loc"],
        "ab_bill_loc_nav": bill["naive_rewrite"]["loc"],
        "ab_bill_loc_dre": bill["dre_rewrite"]["loc"],
        "ab_bill_s101": bill["naive_rewrite"]["seeded_mismatches_by_seed"]["101"],
        "ab_bill_s202": bill["naive_rewrite"]["seeded_mismatches_by_seed"]["202"],
        "ab_bill_s303": bill["naive_rewrite"]["seeded_mismatches_by_seed"]["303"],
        "ab_ship_grid_mm": ship["naive_rewrite"]["differential_mismatches"],
        "ab_ship_grid_tot": ship["differential_cases_total"],
        "ab_ship_reg": ship["naive_rewrite"]["silent_regressions_shipped_without_dre"],
        "ab_ship_rules": ship["hidden_rules_total"],
        "ab_ship_loc_leg": ship["legacy_loc"],
        "ab_ship_loc_nav": ship["naive_rewrite"]["loc"],
        "ab_ship_loc_dre": ship["dre_rewrite"]["loc"],
        "ab_ship_s101": ship["naive_rewrite"]["seeded_mismatches_by_seed"]["101"],
        "ab_ship_s202": ship["naive_rewrite"]["seeded_mismatches_by_seed"]["202"],
        "ab_ship_s303": ship["naive_rewrite"]["seeded_mismatches_by_seed"]["303"],
        "ab_inv_grid_mm": inv["naive_rewrite"]["differential_mismatches"],
        "ab_inv_grid_tot": inv["differential_cases_total"],
        "ab_inv_reg": inv["naive_rewrite"]["silent_regressions_shipped_without_dre"],
        "ab_inv_rules": inv["hidden_rules_total"],
        "ab_inv_loc_leg": inv["legacy_loc"],
        "ab_inv_loc_nav": inv["naive_rewrite"]["loc"],
        "ab_inv_loc_dre": inv["dre_rewrite"]["loc"],
        "ab_inv_s101": inv["naive_rewrite"]["seeded_mismatches_by_seed"]["101"],
        "ab_inv_s202": inv["naive_rewrite"]["seeded_mismatches_by_seed"]["202"],
        "ab_inv_s303": inv["naive_rewrite"]["seeded_mismatches_by_seed"]["303"],
        "ab_seed_101_tot": agg["naive_seeded_mismatches_by_seed"]["101"],
        "ab_seed_202_tot": agg["naive_seeded_mismatches_by_seed"]["202"],
        "ab_seed_303_tot": agg["naive_seeded_mismatches_by_seed"]["303"],
        "ab_seeded_per_seed": agg["seeded_cases_per_seed_total"],
    }


def render_static_demo_svg(m: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 450" width="900" height="450" role="img" aria-label="Measured terminal output of python3 demo/run_demo.py">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#0b1120"/>
    </linearGradient>
    <linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1e293b"/>
      <stop offset="100%" stop-color="#162032"/>
    </linearGradient>
  </defs>
  <rect x="0" y="0" width="900" height="450" rx="12" fill="url(#bg)" stroke="#334155" stroke-width="1"/>
  <rect x="0" y="0" width="900" height="38" rx="12" fill="url(#bar)"/>
  <rect x="0" y="24" width="900" height="14" fill="url(#bar)"/>
  <line x1="0" y1="38" x2="900" y2="38" stroke="#334155" stroke-width="1"/>
  <circle cx="22" cy="19" r="6" fill="#ef4444"/>
  <circle cx="42" cy="19" r="6" fill="#f59e0b"/>
  <circle cx="62" cy="19" r="6" fill="#22c55e"/>
  <text x="450" y="24" text-anchor="middle" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">dre-skills v3.0 — measured demo run (Python {m['demo_py']}, Linux, zero external deps)</text>

  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12.4">
    <text x="24" y="68" fill="#38bdf8">$ <tspan fill="#e2e8f0">python3 demo/run_demo.py --export-artifacts</tspan></text>
    <text x="24" y="96" fill="#93c5fd" font-weight="bold">=== DRE Pricing Core Demo Summary ===</text>

    <text x="24" y="122" fill="#94a3b8">Scan:            <tspan fill="#e2e8f0">{m['demo_scan']}</tspan></text>
    <text x="24" y="144" fill="#94a3b8">Command audit:   <tspan fill="#4ade80">AUDIT-COMMANDS PASS</tspan><tspan fill="#cbd5e1">: all configured commands use clean argv lists</tspan></text>
    <text x="24" y="166" fill="#94a3b8">Neg-ctrl gate:   <tspan fill="#fbbf24">free-text note rejected</tspan><tspan fill="#cbd5e1">; real oracle clean=0 mutated=1 ({m['demo_nc_cases']})</tspan></text>
    <text x="24" y="188" fill="#94a3b8">Differential:    <tspan fill="#4ade80">PASS</tspan><tspan fill="#cbd5e1"> (exit=0, shell=False, {m['demo_cases']}/{m['demo_cases']} outputs + ValueErrors matched)</tspan></text>
    <text x="24" y="210" fill="#94a3b8">Firewall:        <tspan fill="#4ade80">Py AST + importlib alias caught</tspan><tspan fill="#cbd5e1"> (exit 1); clean core PASS</tspan></text>
    <text x="24" y="232" fill="#94a3b8">Speed p50_ms:    <tspan fill="#e2e8f0">{m['demo_p50_old']} -&gt; {m['demo_p50_new']}</tspan><tspan fill="#4ade80">  (R={m['demo_p50_r']}, CI95=[{m['demo_p50_lo']}, {m['demo_p50_hi']}], faster)*</tspan></text>
    <text x="24" y="254" fill="#94a3b8">Speed p95_ms:    <tspan fill="#e2e8f0">{m['demo_p95_old']} -&gt; {m['demo_p95_new']}</tspan><tspan fill="#4ade80">  (R={m['demo_p95_r']}, CI95=[{m['demo_p95_lo']}, {m['demo_p95_hi']}], faster)*</tspan></text>
    <text x="24" y="276" fill="#94a3b8">core_loc:        <tspan fill="#e2e8f0">{m['demo_loc_old']} -&gt; {m['demo_loc_new']}</tspan><tspan fill="#4ade80">  ({m['demo_loc_pct']})</tspan><tspan fill="#64748b">   |  core_complexity: </tspan><tspan fill="#e2e8f0">{m['demo_cpx_old']} -&gt; {m['demo_cpx_new']}</tspan><tspan fill="#4ade80"> ({m['demo_cpx_pct']})</tspan></text>
    <text x="24" y="298" fill="#94a3b8">Extension X-001: <tspan fill="#e2e8f0">old {m['demo_ext_old_f']} files / {m['demo_ext_old_l']} lines ({m['demo_ext_old_b']})</tspan><tspan fill="#64748b"> -&gt; </tspan><tspan fill="#4ade80">new {m['demo_ext_new_f']} file / {m['demo_ext_new_l']} line ({m['demo_ext_new_b']})</tspan></text>
    <text x="24" y="320" fill="#94a3b8">Proof verdict:   <tspan fill="#4ade80" font-weight="bold">{m['demo_verdict']}</tspan><tspan fill="#64748b">  bundle_sha256={m['demo_bundle16']}...</tspan></text>
    <text x="24" y="342" fill="#94a3b8">Self-sign block: <tspan fill="#4ade80">builder rejected, operator rejected</tspan></text>
    <text x="24" y="364" fill="#94a3b8">Clean verify:    <tspan fill="#4ade80">SIGNED by demo-verifier</tspan><tspan fill="#cbd5e1">, per-check exit=0 rerun log, PASS</tspan></text>
    <text x="24" y="386" fill="#94a3b8">Tamper test:     <tspan fill="#f87171">1-byte edit to differential log -&gt; check-proof FAIL (caught)</tspan></text>

    <line x1="24" y1="406" x2="876" y2="406" stroke="#1e293b" stroke-width="1"/>
    <text x="24" y="428" fill="#64748b" font-size="11.3">*Generated from demo/artifacts/demo-summary.json (toy demo; see dre-cli-rescue &amp; booking-ledger-rescue).</text>
  </g>
</svg>
"""


def render_animated_demo_svg(m: dict[str, Any]) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 490" width="920" height="490" role="img" aria-label="Animated terminal demo showing dre.py quickstart, self-rescue proof, demo, multi-fixture ablation, and honest NOT_YET case study">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#090d18"/>
    </linearGradient>
    <linearGradient id="bar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1e293b"/>
      <stop offset="100%" stop-color="#152033"/>
    </linearGradient>
    <style>
      .ln {{ opacity: 0; animation: reveal 16s linear infinite; }}
      .l1 {{ animation-name: r1; }}
      .l2 {{ animation-name: r2; }}
      .l3 {{ animation-name: r3; }}
      .l4 {{ animation-name: r4; }}
      .l5 {{ animation-name: r5; }}
      .l6 {{ animation-name: r6; }}
      .l7 {{ animation-name: r7; }}
      .l8 {{ animation-name: r8; }}
      .l9 {{ animation-name: r9; }}
      .l10 {{ animation-name: r10; }}
      .l11 {{ animation-name: r11; }}
      .l12 {{ animation-name: r12; }}
      .l13 {{ animation-name: r13; }}
      .l14 {{ animation-name: r14; }}
      .l15 {{ animation-name: r15; }}
      .cursor {{ animation: blink 1s step-end infinite; }}
      @keyframes r1  {{ 0%,1% {{ opacity:0 }} 2%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r2  {{ 0%,5% {{ opacity:0 }} 6%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r3  {{ 0%,9% {{ opacity:0 }} 10%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r4  {{ 0%,15% {{ opacity:0 }} 16%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r5  {{ 0%,20% {{ opacity:0 }} 21%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r6  {{ 0%,25% {{ opacity:0 }} 26%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r7  {{ 0%,30% {{ opacity:0 }} 31%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r8  {{ 0%,35% {{ opacity:0 }} 36%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r9  {{ 0%,40% {{ opacity:0 }} 41%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r10 {{ 0%,46% {{ opacity:0 }} 47%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r11 {{ 0%,52% {{ opacity:0 }} 53%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r12 {{ 0%,58% {{ opacity:0 }} 59%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r13 {{ 0%,64% {{ opacity:0 }} 65%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r14 {{ 0%,70% {{ opacity:0 }} 71%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes r15 {{ 0%,76% {{ opacity:0 }} 77%,96% {{ opacity:1 }} 99%,100% {{ opacity:0 }} }}
      @keyframes blink {{ 0%,49% {{ opacity:1 }} 50%,100% {{ opacity:0 }} }}
      @media (prefers-reduced-motion: reduce) {{
        .ln {{ opacity: 1 !important; animation: none !important; }}
        .cursor {{ animation: none !important; opacity: 1 !important; }}
      }}
    </style>
  </defs>

  <rect x="0" y="0" width="920" height="490" rx="12" fill="url(#bg)" stroke="#334155" stroke-width="1"/>
  <rect x="0" y="0" width="920" height="38" rx="12" fill="url(#bar)"/>
  <rect x="0" y="24" width="920" height="14" fill="url(#bar)"/>
  <line x1="0" y1="38" x2="920" y2="38" stroke="#334155" stroke-width="1"/>
  <circle cx="22" cy="19" r="6" fill="#ef4444"/>
  <circle cx="42" cy="19" r="6" fill="#f59e0b"/>
  <circle cx="62" cy="19" r="6" fill="#22c55e"/>
  <text x="460" y="24" text-anchor="middle" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12">dre-skills v3.0 — synced from committed artifacts (Python {m['demo_py']}, Linux, zero deps)</text>

  <g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12.3">
    <text class="ln l1" x="24" y="68" fill="#38bdf8">$ <tspan fill="#f1f5f9">python3 skills/dre/scripts/dre.py quickstart ./src/legacy_pricing</tspan></text>
    <text class="ln l2" x="24" y="90" fill="#94a3b8">  harness: <tspan fill="#4ade80">JS/TS (.mjs) starter created</tspan><tspan fill="#cbd5e1"> (oracle, neg-ctrl, diff, bench, metrics — runs now)</tspan></text>
    <text class="ln l3" x="24" y="112" fill="#94a3b8">  one edit: <tspan fill="#fbbf24">fill CUSTOM_CASES in .dre/starter/oracle.mjs</tspan><tspan fill="#64748b"> · dre.py next guides every step</tspan></text>

    <text class="ln l4" x="24" y="148" fill="#38bdf8">$ <tspan fill="#f1f5f9">python3 case-studies/dre-cli-rescue/run_case_study.py</tspan></text>
    <text class="ln l5" x="24" y="170" fill="#a78bfa" font-weight="bold">=== Flagship Self-Rescue: dre.py ({m['cli_max_file_old']}L monolith -&gt; modular dre_cli/) ===</text>
    <text class="ln l6" x="24" y="192" fill="#94a3b8">  Differential:   <tspan fill="#4ade80">{m['cli_diff_total']} cases</tspan><tspan fill="#cbd5e1"> | {m['cli_diff_preserve']} preserve | {m['cli_diff_approved']} approved v3 | </tspan><tspan fill="#4ade80">{m['cli_diff_unexplained']} unexplained</tspan></text>
    <text class="ln l7" x="24" y="214" fill="#94a3b8">  Auditability:   <tspan fill="#4ade80">max_file {m['cli_max_file_old_raw']}-&gt;{m['cli_max_file_new']} ({m['cli_max_file_pct']})</tspan><tspan fill="#64748b"> · </tspan><tspan fill="#4ade80">max_fn {m['cli_max_fn_old']}-&gt;{m['cli_max_fn_new']} ({m['cli_max_fn_pct']})</tspan><tspan fill="#64748b"> · </tspan><tspan fill="#4ade80">branches {m['cli_br_old']}-&gt;{m['cli_br_new']}</tspan></text>
    <text class="ln l8" x="24" y="236" fill="#94a3b8">  Honest delta:   <tspan fill="#fbbf24">core_loc {m['cli_loc_old_raw']}-&gt;{m['cli_loc_new_raw']} ({m['cli_loc_pct']})</tspan><tspan fill="#64748b"> · startup p50 {m['cli_p50_old_1']}-&gt;{m['cli_p50_new_1']}ms (</tspan><tspan fill="#cbd5e1">R={m['cli_p50_r']}</tspan><tspan fill="#64748b">)</tspan></text>
    <text class="ln l9" x="24" y="258" fill="#94a3b8">  Standard proof: <tspan fill="#4ade80" font-weight="bold">{m['cli_verdict']}</tspan><tspan fill="#cbd5e1"> · neg-ctrl clean=0/mutated=1 · </tspan><tspan fill="#4ade80">SIGNED by cli-verifier</tspan></text>

    <text class="ln l10" x="24" y="294" fill="#38bdf8">$ <tspan fill="#f1f5f9">python3 demo/run_demo.py</tspan></text>
    <text class="ln l11" x="24" y="316" fill="#94a3b8">  Pricing demo:   <tspan fill="#4ade80" font-weight="bold">{m['demo_verdict']}</tspan><tspan fill="#cbd5e1"> · {m['demo_cases']}/{m['demo_cases']} diff · p50 {m['demo_p50_old_2']}-&gt;{m['demo_p50_new_2']}ms* · </tspan><tspan fill="#f87171">1-byte edit caught</tspan></text>
    <text class="ln l12" x="24" y="338" fill="#94a3b8">  Ablation:       <tspan fill="#f87171">naive {m['ab_naive_reg']}/{m['ab_rules']} ({m['ab_naive_grid_mm']}/{m['ab_grid_total']} grid, {m['ab_naive_seed_mm']}/{m['ab_seeded_total']} seeded)</tspan><tspan fill="#64748b"> vs </tspan><tspan fill="#4ade80">DRE {m['ab_dre_reg']}/{m['ab_rules']}</tspan></text>

    <text class="ln l13" x="24" y="374" fill="#38bdf8">$ <tspan fill="#f1f5f9">python3 case-studies/booking-ledger-rescue/run_case_study.py</tspan></text>
    <text class="ln l14" x="24" y="396" fill="#94a3b8">  Booking study:  <tspan fill="#4ade80">{m['bk_bugs']}/{m['bk_bugs']} bugs fixed, {m['bk_diff_unexplained']} unexplained diffs</tspan><tspan fill="#64748b"> | </tspan><tspan fill="#f87171">LOC {m['bk_loc_pct']}, p50 R={m['bk_p50_r']} ({m['bk_p50_cls']})</tspan></text>
    <text class="ln l15" x="24" y="418" fill="#94a3b8">  Strict proof:   <tspan fill="#f87171" font-weight="bold">{m['bk_verdict']} (exit 1)</tspan><tspan fill="#cbd5e1"> -&gt; dre.py verify </tspan><tspan fill="#f87171">refused to sign</tspan><tspan class="cursor" fill="#38bdf8"> ▮</tspan></text>

    <line x1="24" y1="444" x2="896" y2="444" stroke="#1e293b" stroke-width="1"/>
    <text x="24" y="468" fill="#64748b" font-size="11.2">*Generated by scripts/sync_metrics.py from committed artifacts (demo removes JSON deep-clones; prefers-reduced-motion supported).</text>
  </g>
</svg>
"""


def _expected_doc_checks(m: dict[str, Any]) -> dict[str, list[str]]:
    """Every cited artifact metric that must appear verbatim in each doc."""
    return {
        # README cites only headline numbers; the full tables live in
        # docs/evidence.md, which carries the complete token list below.
        "README.md": [
            f"`{m['ab_naive_reg']} / {m['ab_rules']}`",
            f"`{m['ab_naive_grid_mm']} / {m['ab_grid_total']}`",
            f"`{m['ab_naive_seed_mm']} / {m['ab_seeded_total']}`",
            f"`{m['cli_max_file_old_raw']}→{m['cli_max_file_new']}`",
            f"`{m['cli_max_file_pct']}`",
            f"`{m['cli_loc_pct']}`",
        ],
        "docs/evidence.md": [
            f"`{m['ab_naive_reg']} / {m['ab_rules']}`",
            f"`{m['ab_naive_grid_mm']} / {m['ab_grid_total']}`",
            f"`{m['ab_naive_seed_mm']} / {m['ab_seeded_total']}`",
            f"`{m['cli_max_file_old_raw']}→{m['cli_max_file_new']}`",
            f"`{m['cli_max_file_pct']}`",
            f"`{m['cli_max_fn_old']}→{m['cli_max_fn_new']}`",
            f"| `{m['cli_max_fn_old']}` | `{m['cli_max_fn_new']}` |",
            f"| `{m['cli_br_old']}` | `{m['cli_br_new']}` |",
            f"`{m['cli_br_old']}→{m['cli_br_new']}`",
            f"`{m['cli_loc_pct']}`",
            f"`{m['cli_cpx_pct']}`",
            f"`{m['cli_p50_old']} ms`",
            f"`{m['cli_p50_new']} ms`",
            f"`R={m['cli_p50_r']}`",
            f"`[{m['cli_p50_lo']}, {m['cli_p50_hi']}]`",
            f"`{m['cli_tpl_new']}`",
            f"`{m['demo_p50_old']} -> {m['demo_p50_new']} ms`",
            f"`R={m['demo_p50_r']}`",
            f"`{m['demo_p95_old']} -> {m['demo_p95_new']} ms`",
            f"`R={m['demo_p95_r']}`",
            f"`{m['demo_loc_old']} -> {m['demo_loc_new']}`",
            f"`{m['demo_cpx_old']} -> {m['demo_cpx_new']}`",
            f"`{m['bk_loc_pct']}`",
            f"`{m['bk_p50_old']} ms`",
            f"`{m['bk_p50_new']} ms`",
            f"`R={m['bk_p50_r']}`",
            f"`[{m['bk_p50_lo']}, {m['bk_p50_hi']}]`",
            f"`{m['ab_loc_leg']}`",
            f"`{m['ab_loc_nav']}`",
            f"`{m['ab_loc_dre']}`",
        ],
        "docs/index.html": [
            f"{m['ab_naive_reg']}/{m['ab_rules']}",
            f"{m['ab_naive_grid_mm']}/{m['ab_grid_total']}",
            f"{m['ab_naive_seed_mm']}/{m['ab_seeded_total']}",
            f"max_file {m['cli_max_file_old_raw']}→{m['cli_max_file_new']}",
            f"({m['cli_max_file_pct']})",
            f"max_fn {m['cli_max_fn_old']}→{m['cli_max_fn_new']}",
            f"branches {m['cli_br_old']}→{m['cli_br_new']}",
            f"{m['cli_loc_pct']}",
            f"R={m['cli_p50_r']}",
            f"[{m['cli_p50_lo']}, {m['cli_p50_hi']}]",
            f"p50 {m['demo_p50_old_2']}→{m['demo_p50_new_2']}ms",
            f"{m['bk_loc_pct']}",
            f"R={m['bk_p50_r']}",
            f"[{m['bk_p50_lo']}, {m['bk_p50_hi']}]",
        ],
        "examples/EVIDENCE.md": [
            f"`{m['bk_loc_old']} -> {m['bk_loc_new']}`",
            f"`{m['bk_loc_pct']}`",
            f"`{m['bk_p50_old']} -> {m['bk_p50_new']} ms`",
            f"`R={m['bk_p50_r']}`",
            f"`[{m['bk_p50_lo']}, {m['bk_p50_hi']}]`",
            f"`{m['cli_max_file_old']} -> {m['cli_max_file_new']}`",
            f"`{m['cli_max_file_pct']}`",
            f"`{m['cli_loc_old']} -> {m['cli_loc_new']}`",
            f"`{m['cli_loc_pct']}`",
            f"`{m['cli_tpl_new']}`",
            f"`{m['cli_cpx_old']} -> {m['cli_cpx_new']}`",
            f"`{m['cli_cpx_pct']}`",
            f"`{m['cli_p50_old']} -> {m['cli_p50_new']} ms`",
            f"`R={m['cli_p50_r']}`",
            f"`[{m['cli_p50_lo']}, {m['cli_p50_hi']}]`",
            f"`{m['demo_p50_old']} -> {m['demo_p50_new']} ms`",
            f"`{m['ab_naive_reg']}/{m['ab_rules']}`",
            f"`{m['ab_naive_grid_mm']}/{m['ab_grid_total']}`",
            f"`{m['ab_naive_seed_mm']}/{m['ab_seeded_total']}`",
        ],
        "PUBLISH_CHECKLIST.md": [
            "**four** runnable suites",
            f"`max_file {m['cli_max_file_old_raw']}→{m['cli_max_file_new']}`",
            f"`{m['cli_loc_pct']}`",
            f"`R={m['cli_p50_r']}`",
            f"`{m['bk_p50_r']}x`",
            f"`{m['ab_naive_reg']}/{m['ab_rules']}`",
            f"`{m['ab_naive_grid_mm']}/{m['ab_grid_total']}`",
            f"`{m['ab_naive_seed_mm']}/{m['ab_seeded_total']}`",
        ],
        "case-studies/dre-cli-rescue/README.md": [
            f"`{m['cli_max_file_new']}`",
            f"`{m['cli_max_file_pct']}`",
            f"| `{m['cli_max_fn_old']}` | `{m['cli_max_fn_new']}` |",
            f"| `{m['cli_br_old']}` | `{m['cli_br_new']}` |",
            f"`{m['cli_loc_new']}`",
            f"`{m['cli_loc_pct']}`",
            f"`{m['cli_tpl_new']}`",
            f"`{m['cli_cpx_new']}`",
            f"`{m['cli_cpx_pct']}`",
            f"`{m['cli_p50_old']} ms`",
            f"`{m['cli_p50_new']} ms`",
            f"`R={m['cli_p50_r']}`",
            f"`[{m['cli_p50_lo']}, {m['cli_p50_hi']}]`",
            f"(`{m['cli_p50_cls']}`)",
            f"`{m['cli_scope_after']}L`",
            f"`{m['cli_scope_pct']}`",
        ],
        "case-studies/booking-ledger-rescue/README.md": [
            f"`{m['bk_loc_old']}`",
            f"`{m['bk_loc_new']}`",
            f"`{m['bk_loc_pct']}`",
            f"`{m['bk_cpx_old']}`",
            f"`{m['bk_cpx_new']}`",
            f"`{m['bk_cpx_pct']}`",
            f"`{m['bk_mfn_old']}`",
            f"`{m['bk_mfn_new']}`",
            f"`{m['bk_mfn_pct']}`",
            f"`{m['bk_p50_old']} ms`",
            f"`{m['bk_p50_new']} ms`",
            f"`R={m['bk_p50_r']}`",
            f"`[{m['bk_p50_lo']}, {m['bk_p50_hi']}]`",
            f"`{m['bk_ext_old_f']} files / {m['bk_ext_old_l']} lines`",
            f"`{m['bk_ext_new_f']} file / {m['bk_ext_new_l']} lines`",
        ],
        "case-studies/naive-vs-dre-ablation/README.md": [
            f"`{m['ab_bill_grid_mm']} / {m['ab_bill_grid_tot']}`",
            f"`{m['ab_ship_grid_mm']} / {m['ab_ship_grid_tot']}`",
            f"`{m['ab_inv_grid_mm']} / {m['ab_inv_grid_tot']}`",
            f"`{m['ab_naive_reg']} / {m['ab_rules']}`",
            f"`{m['ab_naive_grid_mm']} / {m['ab_grid_total']}`",
            f"`{m['ab_naive_seed_mm']} / {m['ab_seeded_total']}`",
            f"`{m['ab_loc_leg']}`",
            f"`{m['ab_loc_nav']}`",
            f"`{m['ab_loc_dre']}`",
        ],
    }


STALE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("stale dre-cli max_file 522", re.compile(r"(?:2326|2,326)\s*(?:→|->)\s*522\b")),
    ("stale dre-cli max_file 551", re.compile(r"(?:2326|2,326)\s*(?:→|->)\s*551\b")),
    ("stale dre-cli total LOC +30.5%", re.compile(r"\+30\.5%")),
    ("stale dre-cli total LOC +33.0%", re.compile(r"\+33\.0%")),
    ("stale dre-cli branches +45.3%", re.compile(r"\+45\.3%")),
    ("stale dre-cli branches 818", re.compile(r"\b818\b")),
    ("stale dre-cli max_file -76.3%", re.compile(r"-76\.3%")),
    ("stale dre-cli max_file -77.6%", re.compile(r"-77\.6%")),
    ("stale dre-cli core_loc 2806", re.compile(r"\b2,?806\b")),
    ("stale dre-cli templates 3641", re.compile(r"\b3,?641\b")),
    ("stale dre-cli startup 172.28/142.72/0.828", re.compile(r"172\.28|142\.72|0\.828")),
    ("stale booking latency 3.17x/3.08x/3.126/3.076", re.compile(r"3\.17x|3\.08x|3\.126|3\.076")),
    ("stale booking p50 0.1934/0.1824/0.1864/0.5948/0.5783/0.5826", re.compile(r"0\.1934|0\.1824|0\.1864|0\.5948|0\.5783|0\.5826")),
    ("stale booking CI95", re.compile(r"2\.782|3\.368|3\.133|3\.249|3\.094|3\.259")),
    ("stale demo p50/p95/bundle", re.compile(r"1\.5032|0\.1352|1\.5546|0\.1922|bc6684f54497b928|R=0\.090|R=0\.124")),
    ("stale 'three runnable suites'", re.compile(r"three\*{0,2}\s+runnable\s+suites", re.IGNORECASE)),
]

CHECKED_FILES = (
    "README.md",
    "docs/index.html",
    "docs/tutorial.md",
    "docs/concepts.md",
    "docs/cli.md",
    "docs/skills.md",
    "docs/faq.md",
    "docs/evidence.md",
    "examples/EVIDENCE.md",
    "examples/01-lite-module-rescue.md",
    "PUBLISH_CHECKLIST.md",
    "case-studies/dre-cli-rescue/README.md",
    "case-studies/booking-ledger-rescue/README.md",
    "case-studies/naive-vs-dre-ablation/README.md",
    "assets/demo-terminal.svg",
    "assets/demo-terminal-animated.svg",
)


def _sync_svgs(root: Path, m: dict[str, Any], check_only: bool) -> list[str]:
    errors: list[str] = []
    targets = {
        "assets/demo-terminal.svg": render_static_demo_svg(m),
        "assets/demo-terminal-animated.svg": render_animated_demo_svg(m),
    }
    for rel, expected in targets.items():
        p = root / rel
        if check_only:
            if not p.is_file() or p.read_text(encoding="utf-8") != expected:
                errors.append(f"SVG drift: {rel} differs from artifact-generated template (run scripts/sync_metrics.py)")
        else:
            p.write_text(expected, encoding="utf-8")

    # Mirror assets/ -> docs/assets/ byte-for-byte.
    assets_root = root / "assets"
    docs_assets = root / "docs" / "assets"
    for src in sorted(assets_root.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(assets_root)
        dst = docs_assets / rel
        if check_only:
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                errors.append(f"docs/assets drift: docs/assets/{rel.as_posix()} != assets/{rel.as_posix()}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    return errors


def _live_cli_metrics_errors(root: Path) -> list[str]:
    """Flagship structure artifacts must match the live code, not just docs.

    Re-runs case-studies/dre-cli-rescue/metrics.py (identical AST rules)
    against before/dre.py and the live skills/dre/scripts tree and compares
    every raw value with the committed structure-report.json. Any code edit
    that changes max_file/core_loc/... without re-exporting artifacts fails.
    """
    metrics_py = root / "case-studies/dre-cli-rescue/metrics.py"
    struct_path = root / "case-studies/dre-cli-rescue/artifacts/structure-report.json"
    if not metrics_py.is_file() or not struct_path.is_file():
        return ["live metrics check: metrics.py or structure-report.json missing (failing closed)"]
    struct = json.loads(struct_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    for impl, key in (("before", "raw_before"), ("after", "raw_after")):
        cp = subprocess.run(
            [sys.executable, str(metrics_py), "--impl", impl],
            cwd=str(root), text=True, capture_output=True, timeout=60,
        )
        if cp.returncode != 0:
            errors.append(f"live metrics check: metrics.py --impl {impl} failed: {cp.stderr.strip()[:200]}")
            continue
        live = json.loads(cp.stdout)
        committed = struct.get(key) or {}
        for field in sorted(set(live) | set(committed)):
            if live.get(field) != committed.get(field):
                errors.append(
                    f"live metric drift: {key}.{field} committed={committed.get(field)} live={live.get(field)} "
                    "(re-run case-studies/dre-cli-rescue/run_case_study.py --export-artifacts and sync docs)"
                )
    return errors


def verify_metrics(root: Path = ROOT, *, check_only: bool = True) -> list[str]:
    m = load_metrics(root)
    errors = _sync_svgs(root, m, check_only=check_only)
    if check_only:
        errors.extend(_live_cli_metrics_errors(root))
    if not check_only:
        return errors

    for rel, required_list in _expected_doc_checks(m).items():
        p = root / rel
        if not p.is_file():
            errors.append(f"missing doc: {rel}")
            continue
        txt = p.read_text(encoding="utf-8")
        for token in required_list:
            if token not in txt:
                errors.append(f"metric drift in {rel}: missing artifact-synced value {token!r}")

    for rel in CHECKED_FILES:
        p = root / rel
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8")
        for label, rx in STALE_PATTERNS:
            hit = rx.search(txt)
            if hit:
                errors.append(f"stale metric in {rel}: {label} (matched {hit.group(0)!r})")
    # Guard against stale v2 quickstart phrasing in examples/01-lite-module-rescue.md
    ex1 = root / "examples/01-lite-module-rescue.md"
    if ex1.is_file() and "configured\": false" in ex1.read_text(encoding="utf-8"):
        errors.append("stale v2 claim in examples/01-lite-module-rescue.md: quickstart no longer writes configured:false")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--check", action="store_true", help="Exit 1 if any SVG or doc metric drifts from committed artifacts")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if args.check:
        errs = verify_metrics(root, check_only=True)
        if errs:
            print("METRICS-SYNC FAIL:")
            for e in errs:
                print(f"  - {e}")
            return 1
        print("METRICS-SYNC PASS: SVGs, docs/assets/, all checked docs, and live dre_cli metrics match committed JSON artifacts with 0 stale claims.")
        return 0
    _sync_svgs(root, load_metrics(root), check_only=False)
    errs = verify_metrics(root, check_only=True)
    if errs:
        print("Synced SVGs and docs/assets/, remaining doc drift to review:")
        for e in errs:
            print(f"  - {e}")
        return 1
    print("Synced SVGs, docs/assets/, and verified all checked docs match committed JSON artifacts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

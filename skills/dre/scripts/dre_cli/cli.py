"""Argparse CLI definition and entrypoint for dre_cli."""
from __future__ import annotations

import argparse
import sys
from typing import Any

from .card import cmd_card
from .firewall import cmd_blast_radius, cmd_firewall
from .guidance import cmd_doctor, cmd_next
from .measure import cmd_bench, cmd_extension, cmd_structure
from .safety import cmd_audit_commands, cmd_run
from .scan import cmd_archive, cmd_init, cmd_scan, cmd_status
from .starter import cmd_quickstart
from .verify import cmd_check_proof, cmd_pack_verifier, cmd_proof, cmd_verify


def _add_workspace_cmds(sub: Any, root_opt: argparse.ArgumentParser) -> None:
    sc = sub.add_parser("scan", parents=[root_opt], help="Read-only patch-knowledge & hotspot scan (Python + JS/TS)")
    sc.add_argument("path", help="Directory or file to scan")
    sc.add_argument("--limit", type=int, default=20)
    sc.add_argument("--out", help="Optional JSONL path to write candidates")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(func=cmd_scan)

    qs = sub.add_parser("quickstart", parents=[root_opt], help="Scan + generate runnable lite starter harness (Python or JS/TS)")
    qs.add_argument("path", help="Messy directory or file to scan and scaffold")
    qs.add_argument("--name")
    qs.add_argument("--tier", choices=["lite", "standard", "strict"], default="lite")
    qs.add_argument("--mode", choices=["full-core", "partial", "cbse"], default="full-core")
    qs.add_argument("--new-core")
    qs.add_argument("--limit", type=int, default=20)
    qs.add_argument("--operator", default="operator")
    qs.add_argument("--builder", default="builder")
    qs.add_argument("--verifier", default="verifier")
    qs.add_argument("--dry-run", action="store_true")
    qs.add_argument("--force", action="store_true")
    qs.set_defaults(func=cmd_quickstart)

    ini = sub.add_parser("init", parents=[root_opt], help="Initialize .dre/ workspace")
    ini.add_argument("--name", required=True)
    ini.add_argument("--tier", choices=["lite", "standard", "strict"], default="lite")
    ini.add_argument("--mode", choices=["full-core", "partial", "cbse"], default="full-core")
    ini.add_argument("--old-core", action="append", required=True)
    ini.add_argument("--new-core", action="append", required=True)
    ini.add_argument("--allowed-path", action="append")
    ini.add_argument("--forbidden", action="append")
    ini.add_argument("--forbidden-module", action="append")
    ini.add_argument("--no-infer-modules", action="store_true")
    ini.add_argument("--operator", default="operator")
    ini.add_argument("--builder", default="builder")
    ini.add_argument("--verifier", default="verifier")
    ini.add_argument("--force", action="store_true")
    ini.set_defaults(func=cmd_init)

    st = sub.add_parser("status", parents=[root_opt], help="Show workspace summary")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_status)

    dr = sub.add_parser("doctor", parents=[root_opt], help="Diagnose environment & workspace gates with single NEXT command")
    dr.add_argument("--json", action="store_true")
    dr.set_defaults(func=cmd_doctor)

    nx = sub.add_parser("next", parents=[root_opt], help="Show the single highest-priority next command")
    nx.add_argument("--json", action="store_true")
    nx.set_defaults(func=cmd_next)


def _add_gate_cmds(sub: Any, root_opt: argparse.ArgumentParser) -> None:
    sub.add_parser("archive", parents=[root_opt], help="Create sealed SHA256 tar.gz of core.old_paths").set_defaults(func=cmd_archive)

    fw = sub.add_parser("firewall", parents=[root_opt], help="Python AST + JS/TS import + pattern firewall scan")
    fw.add_argument("--allow-empty", action="store_true")
    fw.set_defaults(func=cmd_firewall)

    br = sub.add_parser("blast-radius", parents=[root_opt], help="Verify changes stay inside core.allowed_paths")
    br.add_argument("--base", default="HEAD")
    br.set_defaults(func=cmd_blast_radius)

    ac = sub.add_parser("audit-commands", parents=[root_opt], help="Audit configured commands before running them")
    ac.add_argument("--json", action="store_true")
    ac.add_argument("--strict", action="store_true")
    ac.set_defaults(func=cmd_audit_commands)

    rn = sub.add_parser("run", parents=[root_opt], help="Run configured argv command and record log + SHA256")
    rn.add_argument("name")
    rn.add_argument("--allow-shell", action="store_true")
    rn.set_defaults(func=cmd_run)

    bn = sub.add_parser("bench", parents=[root_opt], help="Run interleaved benchmark with bootstrap 95%% CI")
    bn.add_argument("--allow-shell", action="store_true")
    bn.set_defaults(func=cmd_bench)

    sr = sub.add_parser("structure", parents=[root_opt], help="Run identical structure metrics on old and new")
    sr.add_argument("--allow-shell", action="store_true")
    sr.set_defaults(func=cmd_structure)

    sub.add_parser("extension", parents=[root_opt], help="Evaluate extension drill cost vectors").set_defaults(func=cmd_extension)

    pf = sub.add_parser("proof", parents=[root_opt], help="Seal tier-aware evidence bundle and compute bundle_sha256")
    pf.add_argument("--no-rerun", action="store_true")
    pf.add_argument("--allow-shell", action="store_true")
    pf.set_defaults(func=cmd_proof)

    pk = sub.add_parser("pack-verifier", parents=[root_opt], help="Create clean-room copy (no .git, includes blast-radius snapshot)")
    pk.add_argument("--out", required=True)
    pk.add_argument("--base")
    pk.add_argument("--force", action="store_true")
    pk.set_defaults(func=cmd_pack_verifier)

    vf = sub.add_parser("verify", parents=[root_opt], help="Sign sealed proof bundle as independent verifier")
    vf.add_argument("--by", required=True)
    vf.add_argument("--method", required=True)
    vf.add_argument("--rerun-log")
    vf.add_argument("--confirm-independent", action="store_true")
    vf.set_defaults(func=cmd_verify)

    sub.add_parser("check-proof", parents=[root_opt], help="Verify proof integrity, freshness, archive, negative control, and signature").set_defaults(func=cmd_check_proof)

    cd = sub.add_parser("card", parents=[root_opt], help="Render .dre/proof.json as a shareable Markdown proof card for a PR")
    cd.add_argument("--out", help="Write the card to this file instead of stdout")
    cd.set_defaults(func=cmd_card)


def build_parser() -> argparse.ArgumentParser:
    root_opt = argparse.ArgumentParser(add_help=False)
    root_opt.add_argument("--root", default=argparse.SUPPRESS, help="Project root containing .dre/config.json")
    p = argparse.ArgumentParser(prog="dre.py", description="DRE zero-dependency helper CLI (modular dre_cli package)")
    p.add_argument("--root", default=None, help="Project root containing .dre/config.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    _add_workspace_cmds(sub, root_opt)
    _add_gate_cmds(sub, root_opt)
    return p


def main(argv: list[str] | None = None) -> int:
    # Output contains — / → / …; on Windows the console encoding (cp1252)
    # cannot encode → and print() would crash (e.g. `dre.py card`).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            pass
    args = build_parser().parse_args(argv)
    return int(args.func(args))

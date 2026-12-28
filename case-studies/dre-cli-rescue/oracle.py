#!/usr/bin/env python3
"""Behavior oracle for the dre.py self-rescue case study.

Runs 12 core CLI contract checks against either the committed 2,326-line monolith
(--impl before) or the reconstructed modular package (--impl after) using real
subprocess invocations (independent temp-dir groups run concurrently).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CS_ROOT.parents[1]
BEFORE_CLI = CS_ROOT / "before" / "dre.py"
AFTER_CLI = (CS_ROOT / "after_cli" / "dre.py") if (CS_ROOT / "after_cli" / "dre.py").is_file() else (REPO_ROOT / "skills" / "dre" / "scripts" / "dre.py")


_IN_PROCESS_MAINS: dict[Path, object] = {}


def _load_cli_main(cli_path: Path):
    resolved = cli_path.resolve()
    cached = _IN_PROCESS_MAINS.get(resolved)
    if cached is not None:
        return cached
    parent_str = str(resolved.parent)
    for key in list(sys.modules):
        if key == "dre_cli" or key.startswith("dre_cli."):
            sys.modules.pop(key, None)
    inserted = False
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
        inserted = True
    try:
        spec = importlib.util.spec_from_file_location(f"_dre_oracle_cli_{abs(hash(resolved))}", resolved)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"cannot load {resolved}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = mod.main
    finally:
        if inserted and parent_str in sys.path:
            sys.path.remove(parent_str)
    _IN_PROCESS_MAINS[resolved] = fn
    return fn


def _cli(cli_path: Path, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    if os.environ.get("DRE_FAST_ORACLE") == "1":
        fn = _load_cli_main(cli_path)
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        prev_cwd = Path.cwd()
        rc = 0
        try:
            os.chdir(cwd)
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = int(fn(args))
        except SystemExit as exc:
            if exc.code is None:
                rc = 0
            elif isinstance(exc.code, int):
                rc = exc.code
            else:
                err_buf.write(str(exc.code) + "\n")
                rc = 1
        finally:
            os.chdir(prev_cwd)
        return subprocess.CompletedProcess([sys.executable, str(cli_path), *args], rc, out_buf.getvalue(), err_buf.getvalue())
    return subprocess.run(
        [sys.executable, str(cli_path), *args],
        cwd=str(cwd),
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=60,
    )


def _git_init(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "core.autocrlf", "false"], cwd=str(repo), check=True)
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)


def _group_scan(cli_path: Path, base: Path) -> dict[str, dict]:
    messy = base / "messy"
    messy.mkdir()
    body = ["def bloated(x):"] + [f"    if x == {i}:\n        if x > -1:\n            if x < 99:\n                return {i}" for i in range(8)]
    (messy / "calc.py").write_text("# HACK: keep negative zero\n" + "\n".join(body) + "\n", encoding="utf-8")
    r = _cli(cli_path, ["scan", str(messy), "--json"], base)
    data = json.loads(r.stdout) if r.returncode == 0 else {}
    return {
        "scan_python_hotspot": {
            "exit": r.returncode,
            "ok": r.returncode == 0 and data.get("marker_count") == 1 and data.get("stack", {}).get("primary_language") == "python" and any(h["name"] == "bloated" for h in data.get("hotspots", [])),
        }
    }


def _group_init(cli_path: Path, base: Path) -> dict[str, dict]:
    w_init = base / "init_t"
    (w_init / "old").mkdir(parents=True)
    (w_init / "old" / "a.py").write_text("X = 1\n", encoding="utf-8")
    r_ov = _cli(cli_path, ["init", "--name", "ov", "--old-core", "old", "--new-core", "old/sub"], w_init)
    r_role = _cli(cli_path, ["init", "--name", "sr", "--tier", "strict", "--old-core", "old", "--new-core", "new", "--operator", "op", "--builder", "b", "--verifier", "b"], w_init)
    return {
        "init_overlap_blocked": {"exit_nonzero": r_ov.returncode != 0, "ok": r_ov.returncode != 0},
        "init_strict_same_role_blocked": {"exit_nonzero": r_role.returncode != 0, "ok": r_role.returncode != 0},
    }


def _group_fw_audit(cli_path: Path, base: Path) -> dict[str, dict]:
    w_fw = base / "fw_t"
    (w_fw / "legacy").mkdir(parents=True)
    (w_fw / "legacy" / "mod.py").write_text("VAL = 1\n", encoding="utf-8")
    (w_fw / "core").mkdir()
    (w_fw / "core" / "mod.py").write_text('"""Replaces legacy behavior."""\nVAL = 2\n', encoding="utf-8")
    _cli(cli_path, ["init", "--name", "fw", "--tier", "lite", "--old-core", "legacy", "--new-core", "core", "--forbidden-module", "legacy"], w_fw)
    r_ar = _cli(cli_path, ["archive"], w_fw)
    r_st = _cli(cli_path, ["status", "--json"], w_fw)
    st = json.loads(r_st.stdout) if r_st.returncode == 0 else {}
    r_fc = _cli(cli_path, ["firewall"], w_fw)
    (w_fw / "core" / "mod.py").write_text("import importlib as il\nil.import_module('leg' + 'acy.mod')\n", encoding="utf-8")
    r_fb = _cli(cli_path, ["firewall"], w_fw)
    (w_fw / "core" / "mod.py").write_text("VAL = 2\n", encoding="utf-8")
    cmds = {
        "str_no_opt": {"cmd": "echo hi"},
        "str_with_opt": {"cmd": "echo hi", "shell": True},
        "risky": {"cmd": ["curl", "https://example.invalid"]},
    }
    (w_fw / ".dre" / "commands.json").write_text(json.dumps(cmds), encoding="utf-8")
    r_sh = _cli(cli_path, ["run", "str_no_opt"], w_fw)
    r_sh2 = _cli(cli_path, ["run", "str_with_opt"], w_fw)
    r_au = _cli(cli_path, ["audit-commands", "--strict", "--json"], w_fw)
    srcs = {f["source"] for f in json.loads(r_au.stdout).get("findings", [])} if r_au.stdout.strip() else set()
    return {
        "archive_and_status": {"exit": r_ar.returncode, "ok": r_ar.returncode == 0 and st.get("archive_sealed") is True},
        "firewall_clean_docstring": {"exit": r_fc.returncode, "ok": r_fc.returncode == 0},
        "firewall_ast_importlib_alias_blocked": {"exit": r_fb.returncode, "ok": r_fb.returncode == 1},
        "shell_double_opt_in": {"exit_no_opt": r_sh.returncode, "exit_no_flag": r_sh2.returncode, "ok": r_sh.returncode == 2 and r_sh2.returncode == 2},
        "audit_flags_curl_and_shell": {"exit": r_au.returncode, "ok": r_au.returncode == 1 and "commands.json:risky" in srcs and "commands.json:str_with_opt" in srcs},
    }


def _group_blast_radius(cli_path: Path, base: Path) -> dict[str, dict]:
    w_br = base / "br_t"
    (w_br / "slice").mkdir(parents=True)
    (w_br / "other").mkdir()
    (w_br / "slice" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (w_br / "other" / "b.py").write_text("y = 1\n", encoding="utf-8")
    _git_init(w_br)
    _cli(cli_path, ["init", "--name", "pt", "--mode", "partial", "--tier", "standard", "--old-core", "slice/a.py", "--new-core", "new_slice", "--allowed-path", "new_slice", "--allowed-path", "slice"], w_br)
    (w_br / "slice" / "a.py").write_text("x = 2\n", encoding="utf-8")
    pkt = base / "pkt"
    r_pk = _cli(cli_path, ["pack-verifier", "--out", str(pkt), "--force"], w_br)
    r_br_ok = _cli(cli_path, ["blast-radius", "--root", str(pkt)], base)
    (pkt / "other" / "b.py").write_text("y = 9\n", encoding="utf-8")
    r_br_bad = _cli(cli_path, ["blast-radius", "--root", str(pkt)], base)
    return {
        "blast_radius_snapshot_no_git": {
            "exit_ok": r_br_ok.returncode,
            "exit_leak": r_br_bad.returncode,
            "ok": r_pk.returncode == 0 and not (pkt / ".git").exists() and r_br_ok.returncode == 0 and r_br_bad.returncode == 1,
        }
    }


def _group_nc_bench_verify(cli_path: Path, base: Path) -> dict[str, dict]:
    w_nc = base / "nc_t"
    (w_nc / "legacy").mkdir(parents=True)
    (w_nc / "legacy" / "a.py").write_text("X = 1\n", encoding="utf-8")
    (w_nc / "core").mkdir()
    (w_nc / "core" / "a.py").write_text("X = 1\n", encoding="utf-8")
    (w_nc / "pass_stub.py").write_text("print('trust me')\n", encoding="utf-8")
    _cli(cli_path, ["init", "--name", "nc", "--tier", "strict", "--old-core", "legacy", "--new-core", "core", "--operator", "op", "--builder", "b", "--verifier", "v"], w_nc)
    _cli(cli_path, ["archive"], w_nc)
    (w_nc / ".dre" / "commands.json").write_text(json.dumps({
        "baseline_old": {"cmd": [sys.executable, "pass_stub.py"]},
        "baseline_new": {"cmd": [sys.executable, "pass_stub.py"]},
        "differential": {"cmd": [sys.executable, "pass_stub.py"]},
        "negative_control": {"cmd": [sys.executable, "pass_stub.py"]},
    }), encoding="utf-8")
    for nm in ("baseline_old", "baseline_new", "differential", "negative_control"):
        _cli(cli_path, ["run", nm], w_nc)
    (w_nc / ".dre" / "conformance.json").write_text(json.dumps({"discrepancies_triaged": True, "unexplained_discrepancies": 0}), encoding="utf-8")
    r_pf = _cli(cli_path, ["proof", "--no-rerun"], w_nc)

    b_samples, b_warmups = (2, 0) if os.environ.get("DRE_FAST_ORACLE") == "1" else (5, 1)
    (w_nc / "bstub.py").write_text("import argparse, json\nap=argparse.ArgumentParser(); ap.add_argument('--impl'); a=ap.parse_args()\nprint(json.dumps({'p50_ms': 100.0 if a.impl=='old' else 50.0}))\n", encoding="utf-8")
    bplan = {"command": [sys.executable, "bstub.py", "--impl", "{variant}"], "variants": {"old": "old", "new": "new"}, "samples": b_samples, "warmups": b_warmups, "timeout": 30, "seed": 7, "resamples": 200, "min_improvement": 0.10, "max_regression": 0.05, "min_improved_primary": 1, "metrics": {"p50_ms": {"direction": "lower", "primary": True}}}
    (w_nc / ".dre" / "benchmark.json").write_text(json.dumps(bplan), encoding="utf-8")
    rb_ok = _cli(cli_path, ["bench"], w_nc)
    (w_nc / "bstub.py").write_text("import argparse, json\nap=argparse.ArgumentParser(); ap.add_argument('--impl'); a=ap.parse_args()\nprint(json.dumps({'p50_ms': 100.0 if a.impl=='old' else 130.0}))\n", encoding="utf-8")
    rb_bad = _cli(cli_path, ["bench"], w_nc)

    rv_b = _cli(cli_path, ["verify", "--by", "b", "--method", "self", "--confirm-independent"], w_nc)
    rv_no_log = _cli(cli_path, ["verify", "--by", "v", "--method", "check", "--confirm-independent"], w_nc)
    return {
        "negative_control_free_text_rejected": {"exit": r_pf.returncode, "ok": r_pf.returncode == 1 and "negative_control" in r_pf.stdout},
        "bench_improvement_and_regression": {"exit_fast": rb_ok.returncode, "exit_slow": rb_bad.returncode, "ok": rb_ok.returncode == 0 and rb_bad.returncode == 1},
        "verify_rejects_same_role_and_missing_log": {"exit_builder": rv_b.returncode, "exit_no_log": rv_no_log.returncode, "ok": rv_b.returncode == 1 and rv_no_log.returncode == 1},
    }


def run_preserve_checks(cli_path: Path) -> dict[str, dict]:
    cases: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="dre-cli-oracle-") as td:
        base = Path(td)
        groups = (_group_scan, _group_init, _group_fw_audit, _group_blast_radius, _group_nc_bench_verify)
        if os.environ.get("DRE_FAST_ORACLE") == "1":
            for fn in groups:
                cases.update(fn(cli_path, base))
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                for res in pool.map(lambda fn: fn(cli_path, base), groups):
                    cases.update(res)
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impl", choices=["before", "after"], default="after")
    ap.add_argument("--dre-cli", help="Explicit dre.py path (used by negative_control)")
    args = ap.parse_args()
    cli_path = Path(args.dre_cli).resolve() if args.dre_cli else (BEFORE_CLI if args.impl == "before" else AFTER_CLI)
    results = run_preserve_checks(cli_path)
    failed = [k for k, v in results.items() if not v["ok"]]
    print(json.dumps({"impl": args.impl, "total": len(results), "passed": len(results) - len(failed), "failed": failed, "cases": results}))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())

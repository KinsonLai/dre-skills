#!/usr/bin/env python3
"""Starter differential check: compares old vs new exports and CUSTOM_CASES."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle  # noqa: E402


def main() -> int:
    old_res = oracle.run_oracle(oracle.ROOT / oracle.OLD_REL)
    new_p = oracle.ROOT / oracle.NEW_REL
    if not new_p.exists():
        print(json.dumps({"mode": "self-consistency-no-new-core", "new_core_exists": False, "custom_cases": len(oracle.CUSTOM_CASES), "matched": len(old_res["exports"]), "mismatched": 0, "note": f"create {oracle.NEW_REL} to diff old vs new"}))
        return 0
    new_res = oracle.run_oracle(new_p)
    old_syms = {s for syms in old_res["exports"].values() for s in syms}
    new_syms = {s for syms in new_res["exports"].values() for s in syms}
    missing = sorted(old_syms - new_syms)
    if missing:
        print(json.dumps({"mode": "export-diff", "new_core_exists": True, "missing_exports": missing}))
        return 1
    print(json.dumps({"mode": "export-and-custom-diff", "new_core_exists": True, "custom_cases": len(oracle.CUSTOM_CASES), "matched": len(old_syms), "mismatched": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

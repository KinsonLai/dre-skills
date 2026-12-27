#!/usr/bin/env python3
"""dre.py — Thin zero-dependency entrypoint shim for the modular dre_cli package.

Originally a 2,326-line monolith; reconstructed via DRE into skills/dre/scripts/dre_cli/.
See case-studies/dre-cli-rescue/ for the committed before/ snapshot, ledger,
differential parity proof, and complexity comparison.

Python 3.10+ standard library only.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from dre_cli import __version__  # noqa: E402
from dre_cli.cli import build_parser, main  # noqa: E402

__all__ = ["__version__", "build_parser", "main"]

if __name__ == "__main__":
    raise SystemExit(main())

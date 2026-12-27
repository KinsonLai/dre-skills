# Contributing to dre-skills

Thank you for helping keep Destruct and Reconstruct Engineering practical, honest, and lightweight. See also [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md), and [ROADMAP.md](ROADMAP.md).

## What Makes a Good Contribution

- **Keep skills concise.** `SKILL.md` files use progressive disclosure (budget: `<= 250` lines). Put deep checklists, schemas, and stack adapters in `references/`.
- **Stay zero-dependency.** Helper scripts, validators, and starter templates use Python 3.10+ standard library, Node.js built-ins (for `.mjs` templates), and POSIX/bash or PowerShell only.
- **Stay portable.** Stick to open `SKILL.md` frontmatter fields (`name`, `description`, `license`, `compatibility`, `metadata`) so Claude Code, Codex, and generic agents all load the skills cleanly.
- **Keep evidence honest.** When contributing trial reports, ablations, or stack profiles, include neutral and negative results (flat LOC, slower latency, skipped ablations, unverified gaps). Do not anonymize away failures.
- **Keep `docs/` self-contained.** GitHub Pages serves `/docs` as root. Never use `../` escapes in `docs/`; update `assets/` first and mirror SVG changes into `docs/assets/`.
- **Never commit private data.** Sanitize all repo names, internal paths, tokens, credentials, and personal identifiers before opening a PR.

## Local Checks (Run Before Opening a PR)

```bash
python3 scripts/validate_skills.py
python3 scripts/sync_metrics.py --check
python3 -m unittest discover -s tests -v              # fast default suite (<60s target)
DRE_FULL_TESTS=1 python3 -m unittest discover -s tests -v  # full benchmark iterations
python3 case-studies/dre-cli-rescue/run_case_study.py
python3 case-studies/naive-vs-dre-ablation/run_ablation.py
python3 demo/run_demo.py
python3 case-studies/booking-ledger-rescue/run_case_study.py
```

## Repository Code Layout

- `skills/dre/scripts/dre.py` — thin 25-line entrypoint shim.
- `skills/dre/scripts/dre_cli/` — 11-module CLI package (`__init__.py`, `cli.py`, `common.py`, `firewall.py`, `guidance.py`, `jsts.py`, `measure.py`, `safety.py`, `scan.py`, `starter.py`, `verify.py`).
- `skills/dre/scripts/dre_cli/starter_templates/{py,js}/` — runnable starter harnesses copied by `dre.py quickstart`.
- `scripts/` — `validate_skills.py` (manifests & links) and `sync_metrics.py` (artifact-to-doc/SVG metric sync & drift check).
- `tests/` — `test_skills_valid.py` (manifests, SVGs, `docs/` local HTTP serve check, README links), `test_metrics_sync.py` (artifact metric-drift checks), `test_dre_cli.py`, `test_jsts.py`, `test_install.py`, `test_demo.py`, `test_case_study.py`, `test_cli_rescue.py`, and `test_ablation.py`.

## Updating `dre_cli/` or Starter Templates

If you change `skills/dre/scripts/dre.py`, `dre_cli/`, or `starter_templates/`:
1. Add or update unit tests in `tests/test_dre_cli.py` and/or `tests/test_jsts.py`.
2. Ensure non-honor-system guardrails still reject self-signing, stale evidence, unedited `starter: true` checks, `starter_smoke` / syntax / magic-string negative controls, prose/stuffed/missing-exit rerun logs, and tampered bundles.
3. Verify `--root` works both before and after subcommands, commands default to argv execution (`shell=False`), `audit-commands --strict` flags inline/network/file-write one-liners, and `pack-verifier` never ships `.git`.
4. Confirm `case-studies/dre-cli-rescue/run_case_study.py` still passes all preserve contracts and approved changes (`0` unexplained diffs); if metrics changed, re-export artifacts and run `python3 scripts/sync_metrics.py`.

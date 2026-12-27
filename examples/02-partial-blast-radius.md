# Example 2 — Partial / Conceptual-Ancestor DRE with Blast-Radius Guardrails

Use this when your repo is too big, messy, or actively developed to rewrite the whole core. You rescue **one hot slice** and mechanically enforce that edits cannot leak outside it.

## Scenario

A 400-file web app has a flaky, duplicated invoice-rounding helper embedded in `app/billing/legacy_math.py`, called by three route handlers. Everything else in `app/` must stay untouched.

## Setup with `allowed_paths`

```bash
git checkout -b dre/billing-rounding
python3 ~/.agents/skills/dre/scripts/dre.py init \
  --name billing-rounding --tier standard --mode partial \
  --old-core app/billing/legacy_math.py \
  --new-core app/billing/rounding \
  --allowed-path app/billing/rounding \
  --allowed-path app/billing/legacy_math_shim.py \
  --allowed-path tests/billing \
  --forbidden "legacy_math" \
  --operator maintainer --builder agent-a --verifier agent-b
python3 ~/.agents/skills/dre/scripts/dre.py archive
```

## Enforce the Blast Radius

After implementing the clean slice and pinning the seam with characterization tests:

```bash
python3 ~/.agents/skills/dre/scripts/dre.py blast-radius --base main
python3 ~/.agents/skills/dre/scripts/dre.py firewall
```

If any edit touches `app/routes/`, `migrations/`, or shared config outside `--allowed-path`, `blast-radius` exits `1` and stops the refactor before it balloons into a risky multi-team rewrite.

## Honest Scope Claim

Report gains **for `app/billing/rounding` only**. Do not claim the whole billing system or web app is now faster or cleaner.

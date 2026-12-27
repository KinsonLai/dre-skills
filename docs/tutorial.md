# Tutorial: rescue a small billing module

This walks through one complete rescue. The module is tiny on purpose, so you can see every step. The same flow works on bigger code; it just takes longer and the ledger gets longer.

You'll need Python 3.10 or newer and git. File hashes and timestamps in your output will differ from the ones shown. Verdicts and exit codes should match.

## The module

Create a throwaway repo with one ugly pricing function:

```bash
mkdir dre-tutorial && cd dre-tutorial
mkdir -p src/legacy_billing
touch src/legacy_billing/__init__.py
cat > src/legacy_billing/pricing.py <<'EOF'
# WORKAROUND: VIPs cannot stack SAVE10. The coupon is silently ignored
# for VIP orders. Support asked us not to "fix" this in 2023.
# HACK: orders over 500 ship free, but only after discount, not before.

def total(items, vip=False, coupon=None):
    subtotal = sum(price * qty for price, qty in items)
    if vip:
        subtotal *= 0.92
    elif coupon == "SAVE10":
        subtotal *= 0.90
    shipping = 0 if (vip or subtotal > 500) else 40
    tax = round(subtotal * 0.08, 2)
    return round(subtotal + shipping + tax, 2)
EOF
git init -q && git add -A && git commit -qm init
```

Two rules in there are easy to lose in a rewrite. VIPs don't get the coupon on top of their discount. And free shipping is decided after the discount, not before. A clean rewrite that "fixes" either one changes what customers pay.

Set a shortcut for the CLI. Adjust the path to wherever you cloned dre-skills:

```bash
DRE=~/dre-skills/skills/dre/scripts/dre.py
```

## Step 1: look before you touch anything

`scan` is read-only. It tells you what patch markers and hotspots it found:

```bash
python3 $DRE scan src/legacy_billing
```

```text
DRE scan: /path/to/dre-tutorial/src/legacy_billing
  files=2  non_empty_lines=12  markers=2  git_commits=1  lang=python
  Test runners: unittest
  Largest files: pricing.py (12L), __init__.py (0L)
  Patch markers (verify before adding to ledger):
    - [WORKAROUND] code:pricing.py:1: # WORKAROUND: VIPs cannot stack SAVE10. The coupon is silently ignored
    - [HACK] code:pricing.py:3: # HACK: orders over 500 ship free, but only after discount, not before.
```

Both comments got picked up. Good. Those are exactly the two rules we care about.

## Step 2: scaffold the workspace

```bash
python3 $DRE quickstart src/legacy_billing
```

```text
DRE quickstart : rescue-legacy_billing
  root=/path/to/dre-tutorial  old=src/legacy_billing -> new=src/billing  (mode=full-core, tier=lite, lang=python)
  scan: files=2  lines=12  markers=2  commits=1
  harness: Python (.py) starter created under .dre/starter/ (runnable immediately)
  one edit: fill CUSTOM_CASES in .dre/starter/oracle.py, then remove "starter": true from .dre/commands.json
```

This creates a `.dre/` folder: config, a ledger pre-filled with the two markers as open items, and a starter test harness. Your source files are untouched. The new code will go in `src/billing`, next to the old code, not on top of it.

Whenever you're unsure what to do next, ask:

```bash
python3 $DRE next
# NEXT: dre.py archive
#   why: seal a SHA256 tar.gz backup before changing code
```

`doctor` gives the longer version, with every gate listed as pass, warn, or fail. Right now most of them fail. That's expected. You haven't done anything yet.

## Step 3: write the rules down

Open `.dre/ledger.jsonl`. The two markers are there as `K-001` and `K-002`, marked open and pending. Your job is to turn each one into a plain statement and a decision. Edit them to say what the rule actually is:

```json
{"id": "K-001", "statement": "VIP orders ignore SAVE10 instead of stacking it", "disposition": "preserve", "status": "closed", "evidence": "E2", "oracle": ["vip-coupon-ignored"], "...": "..."}
{"id": "K-002", "statement": "Free shipping threshold applies after discount", "disposition": "preserve", "status": "closed", "evidence": "E2", "oracle": ["free-shipping-after-discount"], "...": "..."}
```

Keep the other fields as they are. `preserve` means the rewrite has to keep this behavior. If you decide a rule is actually a bug, say `change` or `drop` instead, and be ready to defend that in review. The point is that the decision gets written down before the code disappears, not argued about after.

In a real rescue this step is where `dre-harvest` earns its keep. It reads git history, boundary cases, and data shapes, not just comments. See the [skills guide](skills.md).

## Step 4: pin the behavior with an oracle

Open `.dre/starter/oracle.py` and fill in `CUSTOM_CASES`. Each case is one real call and the answer the old code gives today. Work the expected values out by running the old code, not by guessing:

```python
CUSTOM_CASES: list[dict] = [
    {"name": "plain", "file": "pricing.py", "fn": "total", "args": [[[100, 1]]], "kwargs": {}, "expect": 148.0},
    {"name": "vip", "file": "pricing.py", "fn": "total", "args": [[[100, 1]]], "kwargs": {"vip": True}, "expect": 99.36},
    {"name": "vip-coupon-ignored", "file": "pricing.py", "fn": "total", "args": [[[100, 1]]], "kwargs": {"vip": True, "coupon": "SAVE10"}, "expect": 99.36},
    {"name": "free-shipping-after-discount", "file": "pricing.py", "fn": "total", "args": [[[550, 1]]], "kwargs": {"coupon": "SAVE10"}, "expect": 574.6},
]
```

The third case is the important one. A VIP with a coupon pays 99.36, the same as a VIP without one. If the rewrite stacks the coupon, this case catches it.

Now remove `"starter": true` from `.dre/commands.json`, `.dre/benchmark.json`, and `.dre/structure.json`. The quickstart message only mentions `commands.json`; the other two flags matter just as much, and `proof` will name them if you miss them. That flag marks the generated smoke checks as not real yet, and `proof` refuses to certify anything while it's set. Removing it is you saying: these cases are mine now, hold me to them.

Also set `.dre/conformance.json` to `{"discrepancies_triaged": true, "unexplained_discrepancies": 0}` once you've decided the ledger covers what you found. If there are differences you can't explain, put the real count in. The tool will block on it, which is what you want.

## Step 5: archive, then check the oracle can fail

Work on a branch, seal a backup of the old code, and run the baseline against the old code:

```bash
git checkout -b dre/billing
python3 $DRE archive
python3 $DRE run baseline_old
python3 $DRE run negative_control
```

```text
ARCHIVE PASS: .dre/archive/legacy-....tar.gz (2 files, sha256=...)
RUN baseline_old: PASS (exit=0, shell=False, 0.069s) -> .dre/evidence/baseline_old-....log
RUN negative_control: PASS (exit=0, shell=False, 0.21s) -> .dre/evidence/negative_control-....log
```

The negative control deserves a second look. It copies your code, deliberately breaks the function, and checks the oracle fails on the broken copy. If the oracle passes anyway, your cases are too weak to mean anything, and the tool says so. This is the step that separates "tests exist" from "tests would notice".

## Step 6: write the new code

Now the rewrite. In a real project your agent does this under the `dre` skill. Here it's small enough to type:

```bash
mkdir -p src/billing && touch src/billing/__init__.py
cat > src/billing/pricing.py <<'EOF'
VIP_RATE = 0.92
COUPON_RATES = {"SAVE10": 0.90}
FREE_SHIPPING_OVER = 500
SHIPPING = 40
TAX_RATE = 0.08

def total(items, vip=False, coupon=None):
    subtotal = sum(price * qty for price, qty in items)
    if vip:
        subtotal *= VIP_RATE
    elif coupon in COUPON_RATES:
        subtotal *= COUPON_RATES[coupon]
    shipping = 0 if (vip or subtotal > FREE_SHIPPING_OVER) else SHIPPING
    return round(subtotal + shipping + round(subtotal * TAX_RATE, 2), 2)
EOF
```

Same rules, named constants, no leftover comments doing the documentation's job. Note what it does not do: import anything from `legacy_billing`. The firewall checks that:

```bash
python3 $DRE run baseline_new
python3 $DRE run differential
python3 $DRE firewall
```

```text
RUN baseline_new: PASS (exit=0, shell=False, 0.067s) -> .dre/evidence/baseline_new-....log
RUN differential: PASS (exit=0, shell=False, 0.059s) -> .dre/evidence/differential-....log
FIREWALL PASS: 2 file(s) clean (6 module rule(s), 13 pattern(s))
```

Try cheating for a second. Add `from legacy_billing.pricing import total` to the new file and run `firewall` again. It fails. That's the boundary doing its job. Undo it before continuing.

## Step 7: seal the proof

```bash
python3 $DRE doctor
python3 $DRE proof
```

If you forgot to remove a `"starter": true` flag, this is where you find out:

```text
PROOF NOT_YET (tier=lite): bundle_sha256=...
  blocker: uncustomized starter checks remain (benchmark.json, structure.json)
```

Fix that, and you get:

```text
PROOF LITE_PASS (tier=lite): bundle_sha256=...  evidence_files=16
```

`proof` doesn't trust the logs from step 5 and 6. It audits the configured commands first, then re-runs the baseline, differential, and negative control itself, then hash-binds the source tree into the bundle. Edit the new code now and the bundle no longer matches.

One thing to know: if you run `bench` and `structure` on this toy example, they fail. The new file is a bit longer than the old one and no faster. At lite tier those results get recorded but don't block the verdict, because for a single small module, "same behavior, rules written down, boundary clean" is the win. At strict tier they would block. That is how the tiers are meant to differ. [Concepts](concepts.md) explains the tiers.

## Step 8: paste the receipt into your PR

```bash
python3 $DRE card
```

```text
### DRE proof card — `rescue-legacy_billing`: **LITE_PASS**

- Tier/mode: `lite` / `full-core`
- Hidden rules ledgered: 2 (0 still open)
- Oracle: baseline_old=PASS, baseline_new=PASS, differential=PASS, firewall=clean
- Negative control: temp-copy semantic domain mutation of pricing.py::total caught by oracle.py
- Blockers: none
- Bundle: `388158585ce98b62…` (re-check: `dre.py check-proof`)

> Local proof re-executes configured commands and hash-binds the tree; verifier independence is attested, not proven. Generated by dre-skills `dre.py card`.
```

That's the thing a reviewer actually reads. It says what was checked, what the verdict was, and what the proof does not claim.

For anything bigger than a toy, the last step is a second pair of eyes: pack a clean copy with `pack-verifier`, hand it to a fresh agent session or a teammate running `dre-verify`, and let them re-run and sign. The builder doesn't sign their own work. The [skills guide](skills.md) shows how that handoff looks.

## Where to go next

- [Concepts](concepts.md) for why each piece exists.
- [CLI reference](cli.md) for every command you just used, and the ones you didn't.
- [FAQ](faq.md) when something blocks and the message isn't obvious.

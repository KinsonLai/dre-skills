# Runnable Demo — Pricing Core Rescue

A self-contained, zero-dependency before/after demo showing DRE end-to-end in a temporary directory.

## What Is Inside

- `legacy/`: believable vibe-coded patch pile across 3 files (`validation.py`, `discounts.py`, `pricing.py`) — redundant `json.loads(json.dumps(...))` defensive clones, inside-loop `re.compile`, duplicated coupon tables kept synced by hand, and a leftover duplicate-SKU scan from a removed promo-cap patch — preserving hidden business rules (`VIP` free shipping, `VIP` 8% before `bulk` 5%, `SAVE10` silently ignored for VIP, `FLAT500` $50 threshold, half-up tax, empty-cart free shipping, omitted customer defaults to `regular`, exact `ValueError` messages).
- `core/`: reconstructed pure integer-cents core with single-pass totals and a data-driven coupon table.
- `oracle.py`: 12 golden + 14 error + 250 invariant cases (shared by old & new).
- `differential.py`: 605 cases comparing old and new outputs *and* exceptions.
- `negative_control.py`: copies the project into a temp dir, runs `oracle.py --impl new` (exit `0`), removes VIP free shipping in `core/pricing.py`, and re-runs `oracle.py --impl new` subprocess (exit `1`, catching `vip_free_shipping`), emitting structured JSON verified by `dre.py proof`.
- `bench.py`: 240-line order workload that validates an exact SHA256 checksum *before* timing.
- `metrics.py`: identical AST complexity and non-blank/non-comment LOC rules applied to both implementations.
- `drills/student15/`: unmerged extension drill comparing `STUDENT15` diff cost on legacy vs reconstructed core.
- `run_demo.sh` / `run_demo.py`: runs the entire lifecycle in a clean temp directory — verifying that free-text negative-control notes fail `proof`, that `importlib` alias bypasses fail `firewall`, that `audit-commands --strict` passes, that builder/operator self-signing fails, and that a 1-byte log tamper fails `check-proof`.

## Run It

```bash
python3 demo/run_demo.py
# or on POSIX shells:
./demo/run_demo.sh
```

To inspect the generated `.dre/` artifacts afterwards:

```bash
python3 demo/run_demo.py --workdir /tmp/dre-demo-out
```

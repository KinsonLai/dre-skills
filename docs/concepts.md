# Concepts

DRE has a handful of moving parts. None of them are complicated on their own. The value is in the order: rules first, tests that can fail second, rewrite third, proof last. Skip the early steps and the later ones have nothing to stand on.

If you haven't yet, run the [tutorial](tutorial.md) first. It makes all of this concrete in about ten minutes.

## The ledger

The ledger is a list of rules the old code enforces, whether or not anyone meant it to. Each entry gets an ID (`K-001`, `K-002`, ...), a plain-language statement, where the evidence came from, and a decision: preserve, change, or drop.

A good entry sounds like this: "VIP orders ignore SAVE10 instead of stacking it. Source: comment in pricing.py, confirmed by oracle case vip-coupon-ignored. Decision: preserve."

A bad entry sounds like this: "Pricing logic is complex." That tells the rewrite nothing.

Entries carry an evidence grade from E0 to E3. E0 is a candidate the scanner found and nobody has checked. Higher grades mean someone verified the rule against running code or a test. The grade matters because a comment from 2023 might describe behavior that changed in 2024. The ledger is also where bugs get separated from features. If the old code does something wrong and you want the rewrite to fix it, that's a `change` decision with your name on it, not a silent difference a reviewer finds later.

## The oracle

The oracle is a set of real calls with expected outputs, taken from the old code's actual behavior. The same oracle runs against old and new code. If both pass, the rewrite kept the behavior you pinned down.

Pick cases that cover the ledger, not cases that are easy to write. Happy paths are cheap and mostly useless here. The cases that matter are the weird ones: the coupon that gets ignored, the threshold checked after discount, the error message some other system parses.

An oracle is only as good as its cases. DRE can't invent cases for behavior nobody recorded. What it can do is refuse to pretend weak cases are strong ones, which is the next piece.

## The negative control

Here's a test suite that always passes:

```python
def test_total():
    assert total([(100, 1)]) > 0
```

It will pass on the old code, the new code, and almost any broken code in between. Agents write tests like this all the time, not out of malice, just because "add tests" is easy to satisfy in form and hard to satisfy in substance.

The negative control is a check on the checker. The tool copies your code, deliberately breaks a function, and runs the oracle against the broken copy. The oracle has to fail. If it doesn't, your cases don't pin anything down, and `proof` won't certify the rescue until they do.

Without it, "we have tests" tells you very little. With it, you know the tests would notice if the coupon rule vanished.

## The firewall

New code lives in a new path and may not import the old core. That's the whole rule. The firewall enforces it by reading imports: Python through the AST, JS/TS through a parser that understands comments, re-exports, `require`, and dynamic `import()`.

It also catches the usual disguises. `import importlib as il; il.import_module('leg' + 'acy.pricing')` fails. So does reaching the old module through `sys.modules`. In a `src/` layout, `from legacy_billing.pricing import total` fails even though the package name doesn't match the folder path.

Be clear about what this is: static analysis. It reads code, it doesn't run it in a sandbox. Someone with shell access and bad intent can get around a local tool. The firewall exists to catch the much more common case, which is an agent taking a shortcut it thinks is clever, or a human wrapping the old code "temporarily" and forgetting.

For Go, Rust, and Java there are tested regex recipes instead of real parsers. They work, they're weaker, and the docs label them as such.

## Differential testing

The oracle checks cases you thought of. Differential testing compares old and new code across a wider sweep of inputs and reports every place they disagree.

Disagreements aren't automatically failures. If you decided in the ledger to fix a bug, old and new should disagree there, and that difference gets recorded as approved. What blocks a proof is an unexplained difference: behavior changed and nobody wrote down why.

That distinction, approved versus unexplained, is most of what a reviewer needs. A rewrite with 91 approved differences and 0 unexplained ones is easy to review. A rewrite with 3 unexplained ones is not, even if it's smaller.

## The proof bundle

When you run `dre.py proof`, several things happen in order:

1. The configured commands get audited. Anything that looks like an inline script, a network call, or a file-deleting one-liner blocks the proof before it runs. Flagged commands are never executed.
2. The baseline, differential, and negative control checks re-run, right then. Old logs are not trusted as input, so a fabricated log can't substitute for a real oracle.
3. The source tree gets hash-bound into the bundle. Code, oracle, and tests all count. Edit any of them afterwards and `check-proof` fails.
4. A verdict gets computed from the tier rules below.

The bundle proves the configured commands ran and the tree hasn't changed since. It does not prove the commands were meaningful, and it does not prove the verifier was really a different person or agent. That last part is attested, not proven, and every proof card says so. If your threat model includes colluding parties fabricating a whole workspace, no local CLI fixes that.

## Verdicts and tiers

Not every rescue needs the same ceremony. A 100-line module and a payment service shouldn't go through identical gates. So you pick a tier up front, and the verdict means something specific:

- **`lite_pass`** — one module, afternoon-sized. Rules ledgered, oracle locked with a negative control, firewall clean, differential parity. Benchmarks and structure numbers get recorded but don't block. If the new code is a bit longer, that's noted, not fatal.
- **`standard_pass`** — multi-module work or a team PR. Adds a structured ledger with evidence grades, a decision queue for behavior changes, structure metrics, and an extension drill that measures how hard the next change is.
- **`strictly_better`** — the rewrite also has to win. Faster with a confidence interval that excludes "same speed", cleaner on the primary structure metrics, no unexplained differences. This is the tier for performance work and production cutovers.
- **`not_yet`** — the gate said no. Maybe the oracle is still a starter smoke check. Maybe the new code is slower and bigger. Maybe a ledger item is still open. The blockers list says which.

`not_yet` is a normal outcome, not an error state. One of the bundled case studies ends there: six bugs fixed, verdict refused, because the rewrite cost too much size and speed.

## Modes: full-core, partial, and cbse

Tiers say how strict. Modes say how much you're replacing.

**Full-core** is the default. One bounded core, old path archived, new path rebuilt behind the firewall. Pricing, a parser, a rules engine, a state machine. If you can draw a box around it, this is the mode.

**Partial** is for when you can't draw the box, or the box is the whole repo. You pick one hot slice, usually a feature plus the concepts it sits inside. "Players eating" sits inside a diet system, which sits inside a survival system. Rebuilding just the eating code while the diet model underneath is wrong gives you clean code on a broken foundation. Partial mode rebuilds the slice and its conceptual parents, with a strict allowlist of paths it may touch, and it stops if edits leak outside. The seam where new code rejoins old code is the risky part, so contract tests at that boundary are not optional.

**Cbse** (clean-room behavioral spec extraction) is for feature logic with no spec. A fresh context reads the old code and writes down observable behavior: inputs, outputs, edge cases, error strings. Then the rebuild works from the spec, not from the old code. This is useful and also easy to oversell. A spec extracted from buggy code can canonize the bug as intended behavior. So cbse output gets cross-checked against an oracle, gaps go to a human, and it never replaces the ledger. It's a way to read code, not a firewall.

## The verifier

The person or agent who built the rewrite doesn't sign it. A verifier works from a clean packed copy (`pack-verifier` makes one, without `.git`, without secret files, without following symlinks), re-runs the checks, and signs or rejects with concrete blockers.

The verifier doesn't fix things. If a check fails, they report it and stop. The moment the verifier starts patching, they're a second builder and the separation is gone.

In practice this is usually a fresh agent session with the `dre-verify` skill, or a teammate. The [skills guide](skills.md) covers the handoff.

## What DRE is not

It is not a refactoring tool that edits code in place. Incremental refactor skills already do that well. DRE is for replacing a core outright, where the risk is losing behavior nobody documented.

It is not a sandbox, not a security boundary, and not a guarantee that the new code is good. It checks specific things mechanically and says plainly which things it can't check.

And it is not magic when there's no oracle. If nobody can say what the old code should do, the output is "we don't know yet", early, while that's still cheap to hear.

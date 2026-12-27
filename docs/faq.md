# FAQ

Short answers to the places people actually get stuck. If your problem isn't here, run `dre.py doctor` first. It lists every gate and the next command, which settles most confusion.

## Do I need a git repo?

Strongly recommended, not strictly required for the lite flow. Git gives you branch isolation, commit history for the harvest step, and a base ref for blast-radius checks.

Without git, some checks have nothing to compare against. Those fail closed rather than passing vacuously. In partial mode especially, no git and no sealed snapshot means blast-radius can't verify anything, so it blocks.

If your code isn't in git yet, `git init` and one commit before you start is worth the thirty seconds.

## The proof says NOT_YET. Now what?

Read the blockers. They are specific on purpose. The common ones:

- **Uncustomized starter checks remain.** You still have `"starter": true` in `.dre/commands.json`, `.dre/benchmark.json`, or `.dre/structure.json`. Fill in real `CUSTOM_CASES` first, then remove the flags. Removing the flags without real cases just moves the failure to the negative control.
- **Ledger items still open.** Every `K-xxx` entry needs a decision: preserve, change, or drop. Open items mean rules nobody has ruled on yet.
- **Unexplained discrepancies.** Old and new disagree somewhere and the ledger doesn't say why. Either it's a bug in the rewrite, or it's an intended change that needs writing down.
- **Benchmark or structure didn't pass.** At strict tier, slower or bigger blocks the verdict. At lite tier those numbers are recorded but don't block. If you're at strict and the numbers are bad, the options are improve the rewrite, or drop a tier and say why in the PR. Quietly lowering the tier to get a pass is the kind of thing the proof card exists to make visible.

`NOT_YET` is a result, not a crash. One of the bundled case studies ends there. Sometimes the right move is to merge with the blockers stated plainly. Sometimes it's to stop. The tool's job is to make sure you choose knowing which.

## How do I write a good oracle?

Start from the ledger. Every preserved rule deserves at least one case that would fail if the rule vanished. Then add the boring cases: empty input, zero, negative, the boundary value itself and one on each side.

Get expected outputs by running the old code. Never by reasoning about what it should do. The oracle pins what the code does today, including the parts you think are wrong. Deciding what's wrong is the ledger's job.

If the negative control fails, your cases are too weak. It breaks a copy of the code on purpose and your oracle didn't notice. Add cases around the function it mutated until it does notice. It's tedious the first time. It's also the step that makes the rest of the proof mean anything.

## What if nobody knows what the old code should do?

Then you have a harvest problem, not a rewrite problem. Run `dre-harvest` first and see how much can be recovered from comments, history, data shapes, and boundary probing.

Some behavior will stay unknown. Write it in the ledger as unknown, with the risk stated. For high-risk unknowns, the right answer may be to leave that part of the code alone and rescue around it. DRE will tell you early that the oracle is too thin. Hearing that before the rewrite is much cheaper than hearing it after.

## Which languages are supported?

Python and JS/TS get real parsers for the firewall and starter harnesses that run out of the box. Python relative imports across multi-file packages work. JS/TS detection covers ESM, CommonJS, dynamic `import()`, and re-exports.

TypeScript `.ts` files run when a runner is available: Node 22.18+ strips types natively, older Node versions can use `--experimental-strip-types`, and `tsx`, `ts-node`, or `tsc` all work if present. `.tsx` is detection and guidance only. The starter won't execute JSX. Point the cases at compiled `.js` or `.mjs` output, or run the harness under `tsx` or `vitest` yourself. The firewall does scan `.tsx` files.

Go, Rust, and Java get tested regex recipes for the firewall instead of parsers. They catch the common import shapes and miss more than a parser would. They are recipes, not parsers.

## Does it work on Windows?

The CLI is Python standard library only, so yes. Install with `.\install.ps1` in PowerShell. Paths in the docs use forward slashes, which Python handles fine on Windows.

Two things to know. Symlink-based installs can need developer mode or admin rights on Windows, so `--copy` is the path of least resistance there. And line endings matter for hashes: if git converts line endings on checkout, seal and verify on the same machine, or set `core.autocrlf` consistently across the team.

## The firewall flagged my new code. Is it wrong?

Maybe. Check what it caught first. The usual true positives are wrapping the old core "just for one function" or importing a helper that lives in the old path. Both break the boundary the rescue depends on. Move the helper or rewrite it.

False positives do happen, mostly around names that look like the old module but aren't. Similar names like `legacy_billing_helpers` are explicitly not flagged. If you hit a genuine false positive, that's a bug report worth sending, with the smallest reproduction you can make. See [CONTRIBUTING.md](../CONTRIBUTING.md).

What you shouldn't do is add a broad exception to make it pass. 

## Can the same agent build and verify?

It can run the commands. It can't sign. The CLI rejects signing when the verifier name matches the builder or operator, and the rerun log has to show each check actually passing.

One limit: names are strings. The tool records an attestation of independence, it doesn't prove a different human or agent did the work. A fresh session with no memory of the build is the practical version of independence here. A teammate is better. The proof card states this limit so reviewers aren't misled.

## My rewrite is bigger than the old code. Is that failure?

Not automatically. Keeping weird rules costs lines, and named constants take more room than magic numbers. Our own CLI rescue grew total lines by more than half while the biggest file shrank by about 70%. Both numbers are in the evidence, because reporting only the flattering one would be misleading.

What matters is the tier you chose. Lite records size and moves on. Strict requires the primary structure metrics to improve. Pick the tier that matches the promise you're making in the PR, then let the verdict say what it says.

## Do I need API keys or a paid plan?

No. The CLI runs offline with the Python standard library. The skills run inside whatever agent you already use. The bundled evidence suites need no keys either, which is partly why the ablation uses fixed fixtures instead of live models. 

## Where do I report a bypass?

Privately, per [SECURITY.md](../SECURITY.md), if it's a way to fake a proof or slip past the firewall. Those are the reports that matter most. A small reproduction beats a long description every time.

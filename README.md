# dre-skills

[![CI](https://github.com/KinsonLai/dre-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/KinsonLai/dre-skills/actions/workflows/ci.yml) [![GitHub stars](https://img.shields.io/github/stars/KinsonLai/dre-skills?style=flat)](https://github.com/KinsonLai/dre-skills/stargazers)

## Don't merge the AI's rewrite of your legacy billing code until it proves it kept the weird rules.

You know the module. Nobody wrote it in one go. It grew patch by patch, and somewhere in there is a comment like this:

```python
# WORKAROUND: VIPs cannot stack SAVE10. The coupon is silently ignored
# for VIP orders. Support asked us not to "fix" this in 2023.
```

Now your coding agent offers to rewrite the whole thing cleanly. The new version reads better. CI is green. And it stacks the coupon, because nothing in the happy-path tests said not to.

That is the failure this project is built for. DRE (Destruct and Reconstruct Engineering) is a merge gate for agent rewrites of code like that: billing, pricing, discounts, entitlements, permissions. Before anything gets deleted, it writes down the hidden rules it can find. Then it locks a test oracle that has to prove it can fail. The rewrite happens behind an import firewall so the new code can't quietly wrap the old code. At the end, a proof step re-runs the checks itself and either signs the result or refuses with `NOT_YET`.

You get three skills for Claude Code, Codex, and other agents that read `SKILL.md` files, plus a small Python CLI with no dependencies. The old system is a witness, not a blueprint. Patches are knowledge, not trash.

## See it work first

From a clone of this repo, run these from the root. No API keys, nothing to install yet.

```bash
python3 case-studies/naive-vs-dre-ablation/run_ablation.py
```

```text
Aggregate:       happy=12/12 all | naive=20/20 silent regressions (212/262 grid, 345/450 seeded) | dre=0/20 (0/262 grid, 0/450 seeded) | LOC legacy=204 naive=168 dre=224
```

The naive rewrites passed all 12 happy-path tests and still broke all 20 hidden rules. The DRE versions broke none. They were also longer, which is part of the point: keeping weird rules costs lines.

```bash
python3 case-studies/booking-ledger-rescue/run_case_study.py
```

```text
Latent bugs:     6 reproduced in legacy & fixed in core (B1-B6)
Strict verdict:  NOT_YET (exit 1, verify refused to sign) | blockers=2
```

This one fixes six real bugs and still does not get signed, because the new code came out much bigger and slower. A gate that always says yes is not a gate.

Both runs take a few seconds. Your timings will differ from ours; the verdicts should not.

![Animated terminal demo](assets/demo-terminal-animated.svg)

## Install

macOS, Linux, WSL, or Git Bash:

```bash
./install.sh
```

Windows PowerShell:

```powershell
.\install.ps1
```

That installs `dre`, `dre-harvest`, and `dre-verify` into `~/.claude/skills/`, `~/.codex/skills/`, and `~/.agents/skills/`. If you only want one ecosystem, use `./install.sh --target claude` (or `codex`, or `agents`). To install into a single project instead of your home directory, use `--project /path/to/repo --copy`. `./install.sh --help` lists the rest.

You need Python 3.10 or newer. The CLI only uses the standard library.

## Your first rescue

Point `quickstart` at the messy module. It scans the code and writes a `.dre/` folder with a starter test harness. Your source files are not touched.

```bash
python3 skills/dre/scripts/dre.py scan src/legacy_billing
python3 skills/dre/scripts/dre.py quickstart src/legacy_billing
python3 skills/dre/scripts/dre.py next
```

`scan` is read-only. It lists patch markers, big files, and recent commits touching the target, so you can see what you're dealing with before committing to anything. `next` always tells you the single next command, which saves you memorising the workflow.

From there, the process is: fill in a handful of real test cases, let your agent do the rewrite under the `dre` skill, then run `proof` and paste the receipt into your PR with `dre.py card`. The [tutorial](docs/tutorial.md) walks through a complete small example, command by command, including the parts where the tool says no.

A prompt that works well once the skills are installed:

> Use the `dre` skill in lite mode on `src/legacy_billing`, rebuilding into `src/billing`. Write down the hidden rules before deleting anything, lock the oracle first, and report anything that got bigger or slower instead of hiding it.

## How it works

**Write the rules down first.** `dre-harvest` reads the old code and turns comments, magic numbers, and odd branches into ledger entries (`K-001`, `K-002`, ...). Each entry says where the rule came from and whether you want to keep it, change it, or drop it. A rule nobody wrote down is a rule the rewrite will lose.

**Lock an oracle that can fail.** The oracle is a set of real calls with expected outputs, run against both old and new code. It also gets a negative control: the tool deliberately breaks a copy of the code and checks the oracle notices. A test suite that passes no matter what proves nothing, and agents are very good at writing those.

**Rebuild behind a firewall.** New code goes in a new path and is not allowed to import the old core. The firewall checks Python imports through the AST and JS/TS imports through a comment-aware parser, including tricks like `importlib` aliases and `require('leg' + 'acy')`. It's static analysis, not a sandbox.

**Proof re-runs everything.** When you run `dre.py proof`, it audits the configured commands before executing any of them, re-runs the oracle and differential checks itself, and hash-binds the exact source tree into the bundle. A summary the agent wrote about its own work is not accepted as evidence. Edit the code after signing and `check-proof` fails.

**Someone else signs.** The builder can't sign their own proof. A verifier in a fresh context re-runs the checks from a clean copy and signs, or rejects with concrete blockers. One limit worth stating plainly: the tool records that the verifier claimed to be independent. It cannot prove a different human or agent actually did it. Independence is attested, not proven.

Verdicts come in tiers so a small rescue doesn't need the full ceremony: `lite_pass` for a single module, `standard_pass` for team-sized work, `strictly_better` when the rewrite also has to win on speed and size, and `not_yet` when it doesn't earn any of those. [Concepts](docs/concepts.md) explains each piece with examples.

## Why not just ask the LLM, or write characterization tests?

Sometimes you should. If the module is small and you understand it, a careful rewrite with decent tests is fine, and DRE would be overhead.

The trouble starts when the same agent writes the tests and the rewrite. The tests then encode what the agent already believed, which is how you get 12/12 happy-path passes alongside 20 broken rules. Characterization tests written by a human who knows where the bodies are buried don't have that problem. Most of us don't have that human available, or that human left in 2023.

What DRE adds is mostly bookkeeping, enforced by the CLI: rules written down before deletion, an oracle that has to catch a deliberate break, a boundary the new code can't cheat across, and a proof step that re-executes instead of trusting a summary. None of the underlying ideas are new. Strangler Fig, characterization testing, differential testing, and the Mikado Method are all older than this repo and credited in [the evidence page](docs/evidence.md). The part built for agents is the refusal to take the agent's word for it.

## What the evidence actually shows

Four suites ship with the repo and run offline:

- An ablation across billing, shipping, and inventory fixtures where naive rewrites broke `20 / 20` hidden rules (`212 / 262` grid cases, `345 / 450` seeded) and DRE broke `0 / 20`. These are fixed, deterministic fixtures. They are not a trial of live models, and we don't claim otherwise.
- A rescue of this project's own CLI, which started as a single 2,326-line file. The biggest file went `2326→701` (`-69.9%`), the biggest function `230→122`, branches `87→44`. Total lines grew `+58.5%`. Some of that is new features, some is the cost of splitting; the artifacts don't separate the two. Startup timing came out inconclusive, so we don't claim it's faster.
- A pricing demo that reaches `strictly_better`, mostly by removing accidental JSON deep clones. Fun to watch, not a promise about your code.
- The booking case study above, which ends in `NOT_YET`.

The headline metrics in this README and the docs are checked against committed artifacts by `python3 scripts/sync_metrics.py --check`. If a figure drifts, the check fails. The full tables, including the unflattering ones, are in [docs/evidence.md](docs/evidence.md).

## Limits, before you ask

Python and JS/TS get real parsers. Go, Rust, and Java get tested regex recipes, which are weaker. For `.tsx`, support is detection and guidance only: the firewall scans the files, but the starter harness won't execute JSX; point it at compiled output or run it under `tsx` or `vitest` yourself.

The firewall is static analysis. A determined agent with shell access can get around a local CLI, and no amount of hashing changes that. What the tool does is make the common shortcuts fail loudly: wrapping the old code, faking a test log, signing your own work, editing evidence after the fact.

It also won't save a rewrite with no oracle. If nobody can say what the old code is supposed to do, DRE will tell you that early instead of after the merge. Hearing that before the merge is the cheap version.

## Documentation

- [Tutorial](docs/tutorial.md): one small billing module, start to finish, with real output.
- [Concepts](docs/concepts.md): ledger, oracle, negative control, firewall, proof, and the verdict tiers, in plain language.
- [Skills guide](docs/skills.md): when to reach for `dre`, `dre-harvest`, or `dre-verify`, with example prompts.
- [CLI reference](docs/cli.md): every `dre.py` command and flag.
- [Evidence](docs/evidence.md): the numbers, the case studies, and the caveats.
- [FAQ](docs/faq.md): no git repo, `NOT_YET` verdicts, Windows, JS/TS support, and other places people get stuck.

Worked examples live in [examples/](examples/), including a lite rescue, a partial rescue of one hot slice, and notes from two real trials where the results were flat rather than impressive.

## Contributing

Bug reports with a small reproduction are the most useful thing you can send, especially firewall bypasses and ways to fake a proof. [CONTRIBUTING.md](CONTRIBUTING.md) covers the basics, [SECURITY.md](SECURITY.md) covers reporting holes privately, and [ROADMAP.md](ROADMAP.md) says what isn't built yet.

Run the checks before opening a PR:

```bash
python3 scripts/validate_skills.py
python3 scripts/sync_metrics.py --check
python3 -m unittest discover -s tests
```

The test suite takes about two minutes because it runs the demos and case studies end to end.

## Clone and install

```bash
git clone https://github.com/KinsonLai/dre-skills.git && cd dre-skills && ./install.sh
```

## License

MIT. See [LICENSE](LICENSE).

# Skills guide

There are three skills. Most of the time you only invoke one of them directly. The other two are roles you hand to a fresh session when you want a second pair of eyes that hasn't seen your reasoning.

| Skill | Job | Edits code? |
|---|---|---|
| `dre` | Run the whole rescue: ledger, oracle, rebuild, proof | Yes, in the new path |
| `dre-harvest` | Read old code, write down the hidden rules | No, read-only |
| `dre-verify` | Re-run checks from a clean copy, sign or reject | No, read-only |

Install them with `./install.sh` from the repo root. That puts all three where Claude Code, Codex, and generic `SKILL.md` agents look for them. The [README](../README.md#install) covers the flags.

## dre: the main workflow

Use this when you want a module replaced. Name the old path, the new path, and how strict to be. If you don't name a tier, the skill should ask or pick lite for small modules and say so.

> Use the `dre` skill in lite mode on `src/legacy_billing`, rebuilding into `src/billing`. Write down the hidden rules before deleting anything, lock the oracle first, and report anything that got bigger or slower instead of hiding it.

> Use the `dre` skill in standard mode, partial, on the checkout discount logic in `src/cart`. The rest of cart stays as it is. Stop and tell me if edits need to leak outside the discount code.

> Use the `dre` skill in strict mode on `src/pricing`. The rewrite has to be faster, not just cleaner, and I want the benchmark locked before you start.

Things worth saying in the prompt, because the agent can't guess them:

- Which behaviors are bugs you're happy to lose, and which oddities must survive.
- Whether bigger-but-clearer is acceptable, or size and speed are hard limits.
- Where the new code should live, if you have a preference.

What you should get back: a ledger you can read, oracle cases that cover the weird rules, a proof verdict, and a `dre.py card` receipt for the PR. If the verdict is `NOT_YET`, you should get the blockers in plain language, not a sales pitch for merging anyway.

## dre-harvest: read first, decide later

Use this when you're not sure a rescue is worth it, or when you want the rules written down before anyone touches code. It's read-only, so it's safe to point at production code you barely understand.

> Use the `dre-harvest` skill on `src/legacy_billing`. I want the hidden rules as a ledger: what each rule is, where you found it, and which ones look like bugs rather than features. Don't change any code.

> Use the `dre-harvest` skill to extract a behavioral spec from `src/notifications`. Observable behavior only: inputs, outputs, edge cases, exact error strings. Flag anything you had to guess.

The output is either a `K-xxx` ledger or a behavioral spec. Read it like you'd read a colleague's notes: mostly right, occasionally confident about something wrong. The evidence grades tell you which entries were verified against running code and which are still guesses from comments.

A harvest on its own is useful even if you never do the rescue. It also gives the next person who touches that module a fighting chance.

## dre-verify: the second pair of eyes

Use this after a rescue, in a fresh session that didn't build the thing. Fresh matters. A verifier who watched the reasoning will agree with it.

First pack a clean copy. This strips `.git`, excludes secret files, and doesn't follow symlinks:

```bash
python3 skills/dre/scripts/dre.py pack-verifier --out /tmp/verify-copy
```

Then, in the fresh session:

> Use the `dre-verify` skill on `/tmp/verify-copy`. Audit the commands before running anything, re-run the checks, and sign the proof or reject it with concrete blockers. Don't fix anything yourself.

The verifier re-runs the oracle, differential, firewall, and benchmarks, checks the proof bundle still matches the tree, and signs with a rerun log showing each check passing. If something fails, you get blockers you can reproduce, not a vibe.

Two rules keep this meaningful. The builder never signs their own proof; the CLI rejects that. And the verifier never patches code to make checks pass. The moment they do, they're a co-author.

One limit to keep in mind: the tool records that the verifier claimed independence. It can't prove a different human or agent did the work. Treat the signature as "someone attested to this", because that's what it is.

## Which one do I actually need?

Start with `dre`. It covers the common case and pulls in the harvest and verify steps as part of the workflow.

Reach for `dre-harvest` alone when the question is "what does this code even do" rather than "replace it". Reach for `dre-verify` alone when someone else, human or agent, already did a rescue and you want it checked before merge.

If you're not sure a module is worth rescuing at all, run `scan` first. It's read-only, takes a second, and the marker list usually settles the argument:

```bash
python3 skills/dre/scripts/dre.py scan src/legacy_billing
```

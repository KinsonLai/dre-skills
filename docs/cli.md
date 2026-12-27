# CLI reference

`dre.py` is the helper CLI the skills drive. You can also run it yourself, which is handy for checking one gate without starting an agent session.

```bash
python3 skills/dre/scripts/dre.py <command> [options]
```

Every command accepts `--root <path>`, the project root containing `.dre/config.json`. It defaults to the current directory. Exit code 0 means the check passed. Exit code 1 means a gate said no. Exit code 2 means you asked for something that doesn't make sense yet, like a proof card before any proof exists.

If you forget where you are in the workflow, `next` tells you. If you want the full picture, `doctor` lists every gate.

## Looking around

### `scan <path>`

Read-only scan of a file or directory. Lists patch markers (`TODO`, `HACK`, `WORKAROUND`, and friends), the biggest files, complexity hotspots, and recent commits touching the target. Nothing is written unless you ask.

- `--limit <n>`: cap how many markers and hotspots get listed.
- `--out <path>`: also write the candidates as JSONL, ready to seed a ledger.
- `--json`: machine-readable output.

### `status`

One-screen summary of the workspace: mode, tier, branch, archive state, ledger counts, check results, proof verdict.

- `--json`: machine-readable output.

### `doctor`

Full diagnostics. Every gate as pass, warn, or fail, then the single next command. This is the command to run when something is blocked and you want to know what, exactly.

- `--json`: machine-readable output.

### `next`

Just the next command and why. For when `doctor` is more than you need.

- `--json`: machine-readable output.

## Setting up

### `quickstart <path>`

The usual entry point. Scans the target, creates `.dre/` with config, a pre-filled ledger, and a starter test harness that runs immediately. Your source files are not modified. Refuses to run on the repo root itself, since that would put `.dre/` in the wrong place.

- `--name <name>`: workspace name. Defaults to something derived from the path.
- `--tier lite|standard|strict`: how strict the gates are. Default lite. See [concepts](concepts.md#verdicts-and-tiers).
- `--mode full-core|partial|cbse`: how much you're replacing. Default full-core.
- `--new-core <path>`: where the new code will live. Defaults to a sibling path with the `legacy_` prefix dropped.
- `--limit <n>`: cap scan candidates seeded into the ledger.
- `--operator`, `--builder`, `--verifier <name>`: record who fills each role. The builder and verifier must differ at signing time.
- `--dry-run`: show what would be created, write nothing.
- `--force`: overwrite an existing `.dre/` workspace. Careful: this discards the old ledger and evidence.

### `init`

The manual version of `quickstart`, for when you want to set paths and rules yourself instead of accepting the scan's guesses.

- `--name <name>`: required.
- `--old-core <path>`, `--new-core <path>`: both required. Repeat `--old-core` or `--new-core` for multiple paths.
- `--tier lite|standard|strict`, `--mode full-core|partial|cbse`: same as quickstart.
- `--allowed-path <path>`: repeatable. In partial mode, the only paths edits may touch.
- `--forbidden <pattern>`: repeatable. Extra firewall patterns, as regexes.
- `--forbidden-module <name>`: repeatable. Extra module names the new code may not import.
- `--no-infer-modules`: don't derive forbidden module names from the old paths. Rarely what you want; the inference is what catches `src/` layout imports.
- `--operator`, `--builder`, `--verifier <name>`: role names.
- `--force`: overwrite an existing workspace.

## Running checks

### `archive`

Seals a SHA256 tarball of the old core into `.dre/archive/`. Do this before changing code. Later checks verify the archive still matches what was sealed.

### `run <name>`

Runs one configured command from `.dre/commands.json` and records the log plus its hash. The usual names are `baseline_old`, `baseline_new`, `differential`, and `negative_control`.

- `--allow-shell`: permit commands that need a shell. Off by default, and recorded in the evidence when used. Commands run as argv lists with `shell=False` otherwise.

### `firewall`

Checks the new code doesn't import or wrap the old core. Python imports go through the AST, JS/TS through a comment-aware parser, plus any regex patterns from the config. Static analysis only, not a sandbox.

- `--allow-empty`: pass even if the new path has no files yet. Useful early, meaningless later.

### `blast-radius`

Checks that changed files stay inside the allowed paths. Needs git history or a sealed snapshot to compare against. With neither, it fails closed instead of reporting a vacuous pass.

- `--base <ref>`: git ref to compare against.

### `audit-commands`

Reads the configured commands and flags anything risky before it runs: inline scripts like `python3 -c`, network calls, file-deleting one-liners, secret-looking environment references, path escapes. `proof` runs this first and refuses to execute flagged commands.

- `--strict`: treat medium findings as blockers too, not just high ones.
- `--json`: machine-readable output.

### `bench`

Runs the configured benchmark, old and new interleaved, and reports the ratio with a bootstrap 95% confidence interval. "Faster" means the interval excludes 1.0, not just that the median moved.

- `--allow-shell`: as with `run`.

### `structure`

Runs the same structure metrics on old and new code: lines, complexity, biggest file, biggest function, nesting. Same counting rules both sides, so the comparison means something.

- `--allow-shell`: as with `run`.

### `extension`

Scores an extension drill: how many files and lines a representative new feature costs in old code versus new. Cheaper to extend is part of what a rescue is supposed to buy you.

## Proof and signing

### `proof`

Seals the evidence bundle and computes the verdict for your tier. It audits commands before executing anything, re-runs the baseline, differential, and negative control itself, then hash-binds the source tree. Recorded logs from earlier runs are not trusted as input.

- `--no-rerun`: seal from existing results without re-executing. Exists for debugging. A bundle sealed this way is weaker and says so.
- `--allow-shell`: as with `run`.

Exit code 0 for a passing verdict, 1 for `NOT_YET`. The blockers list tells you why.

### `card`

Renders `.dre/proof.json` as a Markdown receipt for a PR description: verdict, ledger counts, check results, blockers, bundle hash, and the limits in one block.

- `--out <path>`: write to a file instead of stdout.

Refuses with exit code 2 if there's no proof yet.

### `pack-verifier`

Makes a clean copy of the project for an independent verifier. No `.git`, no secret files (`.env*`, key files, credential-named files, `.aws`, `.ssh`), and symlinks are never followed. Excluded items are counted in the output so the verifier knows what was left out. A blast-radius snapshot travels with the copy so changes can still be checked.

- `--out <path>`: required. Where the copy goes.
- `--base <ref>`: git ref for the blast-radius snapshot.
- `--force`: replace an existing output directory. It refuses to delete your project, its parent directories, your home, or a directory that doesn't look like a verifier packet.

### `verify`

Signs a sealed proof bundle as the independent verifier. Run this in the packed copy or a fresh worktree, not in the builder's workspace, and not as the builder. The CLI rejects self-signing.

- `--by <name>`: required. Who is signing. Must differ from builder and operator.
- `--method <text>`: required. How you verified, in your own words.
- `--rerun-log <path>`: transcript of the checks you re-ran. Each required check needs its own block ending in `exit=0`. Prose summaries, stuffed echo blocks, and missing exits are rejected. Required on every tier.
- `--confirm-independent`: attest that you're independent of the builder. This is an attestation, not proof, and the card says so.

### `check-proof`

Verifies a sealed bundle end to end: hashes still match the tree, evidence is fresh, the archive is intact, the negative control was real, and the signature is present and valid. Run it after signing, and any time you want to know whether a bundle still means anything.

## A typical sequence

```bash
python3 $DRE scan src/legacy_billing
python3 $DRE quickstart src/legacy_billing
# fill in CUSTOM_CASES, settle the ledger, remove "starter": true flags
python3 $DRE archive
python3 $DRE run baseline_old
python3 $DRE run negative_control
# write the new code, or let the dre skill do it
python3 $DRE run baseline_new
python3 $DRE run differential
python3 $DRE firewall
python3 $DRE proof
python3 $DRE card
```

The [tutorial](tutorial.md) runs this exact sequence on a sample module with real output.

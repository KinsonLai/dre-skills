# Fresh-Context Verification: Mechanical Gates + Attested Independence (v3)

"I opened a new tab and checked it myself" is an honor system. Builder context leaks confirmation bias, forgotten workarounds, and skipped commands. DRE replaces casual sign-off with **mechanical separation, tier-aware proof gates, proof-time re-execution, source-tree hash binding, content-checked rerun logs, and cryptographic freshness** — while verifier independence itself remains attested, not proven (see Honest Limits).

## What Is Mechanically Enforced (`dre.py` / `dre_cli/`)

| Check | How it blocks honor-system failure |
|---|---|
| **Proof bundle integrity** | `dre.py proof` computes `bundle_sha256` over canonical proof JSON and stores the SHA256 + byte size of every evidence file (plans, logs including `negative_control`, ledger, artifacts, archive tar, config snapshot). Editing *one byte* of any file or `proof.json` breaks `check-proof`. |
| **Tier-aware verdicts** | `proof` enforces configured rigor instead of one-size-fits-all: `lite` -> `lite_pass` (behavior + oracle + neg-control + firewall + archive; configured benchmark/structure/extension metrics are recorded in the bundle but do not gate lite), `standard` -> `standard_pass` (+ structure + extension), `strict` -> `strictly_better` (+ interleaved benchmark). Signing requires a `--rerun-log` transcript on every tier. Any failed gate yields `not_yet` (`exit 1`). |
| **No rubber-stamping starter checks** | `dre.py quickstart` tags generated checks with `"starter": true`. `dre.py proof` refuses to certify any workspace with remaining `"starter": true` entries in `commands.json`, `benchmark.json`, or `structure.json`. |
| **Semantic negative control** | `dre.py proof` rejects free-text notes in `config.json`. It requires an executed `negative_control` log matching `log_sha256` whose final JSON proves the real oracle ran clean (`baseline_exit_code == 0`) and failed on mutation (`mutated_exit_code != 0`, `mutation_detected == true`, `oracle_command`). It also **rejects `starter_smoke` / parse-only / syntax / magic-string** evidence (including `mutation_kind` in `starter_smoke`, `syntax`, `parse`, `magic_string`, `semantic_domain_mutation: false`, or `failing_cases` prefixed with `starter_smoke`), even if `"starter": true` is removed. |
| **Argv-only execution & strict audit** | Commands run with `shell=False` by default. String commands fail unless BOTH `"shell": true` AND `--allow-shell` are provided (recorded as `shell_used: true`). `dre.py audit-commands --strict` flags `shell: true`, inline interpreters (`python3 -c`, `node -e` / `--eval` / `-p`, `deno eval`, `ruby/perl/php -e`), network tools/one-liners (`curl`, `wget`, `urllib.request`, `requests.get`, `fetch(`, `http.request`, `socket.connect`), file-write/delete one-liners (`write_text`, `open(..., 'w')`, `fs.writeFileSync`, `shutil.rmtree`, `os.remove`, `rmSync`), secret env refs, and `..` path escapes. |
| **Sealed config** | `proof` snapshots `.dre/config.json` to `.dre/evidence/config-at-proof.json` **and** seals `config_sha256` in the bundle. Any post-proof config edit (swapping `owners.verifier`, downgrading tier, widening paths) fails `verify` and `check-proof`; re-run `proof` after legitimate config changes. |
| **Role separation** | `dre.py verify` rejects signing if `--by` matches `config.owners.builder` or `config.owners.operator`, or does not match `config.owners.verifier`. |
| **No signing failing verdicts** | `dre.py verify` accepts only `lite_pass` / `standard_pass` / `strictly_better` on `lite`, `standard_pass` / `strictly_better` on `standard`, and `strictly_better` on `strict`. It refuses to sign `not_yet` or stale bundles. |
| **Clean-room verifier packet (no `.git`, no secrets, no symlinks)** | `dre.py pack-verifier --out <dir>` strips builder narration, chat history, and `.git`, excludes secret files/dirs (`.env*`, `*.pem`/`*.key`, credential/secret-named, `.aws`/`.ssh`/…), and never follows symlinks (outside or dangling links are excluded and counted), while writing `.dre/blast-radius-snapshot.json` so `dre.py blast-radius` still enforces `allowed_paths` offline without `.git`. Configured core paths under skipped dirs (`build/`, `node_modules/`) are packed and hash-bound too. `--force` only replaces a previous packet (marker file) or empty dir — never the project, an ancestor, or an arbitrary populated directory. In `partial` mode, packing/proof **fail closed** when there is no `.git` and no snapshot evidence. |
| **Proof re-execution + source binding** | `dre.py proof` re-runs `baseline_old`/`baseline_new`/`differential`/`negative_control` itself at seal time; recorded `results.json`/logs are never trusted input, so fabricated logs cannot substitute for a real oracle. The bundle hash-binds the exact source tree (`source_manifest`: code, oracle, tests; secrets by name only, symlinks by target), so any post-sign edit fails `check-proof` — including edits inside `build/`/`node_modules/` when those hold configured core paths. The firewall likewise fails closed on unreadable/non-UTF-8 or symlinked core files instead of skipping them. |
| **Content-verified rerun logs** | `--rerun-log <path>` is mandatory for signing on every tier; `validate_rerun_log()` parses `$ <command>` / `>>> <command>` blocks, rejects dummy headers (`echo`, `printf`, `cat`, `true`, `:`), rejects any non-zero `exit=` / `exit_code=` anywhere in the log (without misreading JSON fields like `mutated_exit_code`), rejects explicit `FAIL` lines or `"mutation_detected": false`, and binds **each required check to its own distinct `exit=0` block** (`oracle_old`, `oracle_new`, `differential`, `negative_control`, `firewall`, plus `blast_radius` on `partial` mode and `bench` + `metrics`/`structure` on `strict` tier). Prose-only logs, stuffed single-block echoes, missing `exit=0`, or one failing check all fail. `check-proof` re-validates both SHA256 and block structure. |
| **Tamper check** | `dre.py check-proof` recomputes `bundle_sha256`, verifies every file in `evidence[]`, rejects `starter_smoke` negative-control records, verifies `verifier.json` matches `proof.json` and role separation, and re-validates `--rerun-log` hash and content. |
| **Three-layer static firewall caveat** | Python AST + comment-safe JS/TS parser (ESM `import`/`export ... from`, side-effect `import`, CJS `require`/aliases/`module.require`/`createRequire`/constant folding, dynamic `import()`, `eval`/`new Function`) + regex patterns. **Not** a runtime sandbox — pair with OS/container isolation and independent review. |

## Honest Limits

No local CLI can stop a human and an agent who **actively collude** to fabricate inputs and impersonate another reviewer. Proof shows the configured commands ran on the sealed tree; it does not prove the verifier is a distinct human/agent (independence is attested, role separation is identity-string separation) or that the configured commands are meaningful. The goal is to make **honesty cheaper and easier than faking**, and to make accidental drift, stale results, unedited starter smoke checks, and lazy self-certification fail loudly.

## Exact Verification Workflow

```bash
# 1. Builder seals tier-aware proof (runs inside isolated DRE repo/branch)
python3 <skill-dir>/scripts/dre.py proof

# 2. Pack a clean-room copy (excludes builder chat history & .git; saves blast-radius snapshot)
python3 <skill-dir>/scripts/dre.py pack-verifier --out /tmp/dre-verify-packet

# 3. Separate fresh-context agent, subagent, CI runner, or human runs in /tmp/dre-verify-packet:
#    - Audits VERIFIER_TASK.md and runs 'dre.py audit-commands --root . --strict' first
#    - Runs baseline_old, baseline_new, differential, negative_control, firewall
#      (+ blast-radius in partial mode; + bench & metrics/structure in strict tier)
#    - Captures commands, stdout, and 'exit=0' lines into /tmp/dre-verify-rerun.log
#    - Does NOT modify code or overwrite the original .dre/ directory during rerun!

# 4. Only if all checks pass and bundle matches, verifier signs in the project directory:
python3 <skill-dir>/scripts/dre.py verify \
  --by "<verifier-name>" \
  --method "fresh-context clean-copy rerun: oracle, diff, neg-control, firewall, bench, metrics, ledger K-001, drill X-001" \
  --rerun-log /tmp/dre-verify-rerun.log \
  --confirm-independent

# 5. Confirm end-to-end integrity anytime afterwards:
python3 <skill-dir>/scripts/dre.py check-proof
```

> **Why rerun in `/tmp/dre-verify-packet` instead of the working repo?** Running `bench`, `structure`, or `proof` inside the original `.dre/` overwrites result/evidence files and invalidates the bundle hash you are trying to verify. Always rerun in the clean packed copy, compare outcomes, and only sign the untouched original bundle.

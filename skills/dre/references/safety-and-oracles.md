# Safety, Isolation, Archive, Rollback, and Oracles

## 1. Isolation Before Touching Anything

- Always start on a dedicated branch or worktree:
  ```bash
  git checkout -b dre/<target>
  # or, to keep main untouched alongside your work:
  git worktree add ../<repo>-dre -b dre/<target>
  ```
- Never perform destruct or reconstruction directly on `main`/`master`, shared staging, or production.
- Never copy secrets, API keys, customer PII, or production credentials into fixtures, ledgers, logs, or proof bundles. Sanitize first; if unsure, stop and ask.

## 2. Archive Before Destruct

Before removing, moving, or isolating old code, create a read-only archive with SHA256:

```bash
python3 <skill-dir>/scripts/dre.py archive
```

This creates `.dre/archive/legacy-<timestamp>.tar.gz` and records its SHA256, file count, and git HEAD in `.dre/archive.json`.
- Never overwrite or delete an existing sealed archive to "clean up" history.
- Archiving is evidence preservation — it does **not** disable the old runtime in production.

## 3. Rollback Requirements

Write `.dre/rollback.json` (or PR rollback section for Lite):
- **Strategy:** git revert / feature flag / blue-green / canary revert.
- **Triggers:** measurable stop conditions (error rate, latency spike, mismatch count, crash, business KPI drop).
- **Data compatibility:** if state/DB is involved, confirm old code can read data written during rollout or include a tested reverse migration.
- **Rehearsal:** for Standard/Strict, actually test reverting to the archived/old path and rerunning `baseline_old`.

## 4. Oracle Design Rules

An oracle must judge **both** old and new without trusting either implementation.

1. **Test at the public seam** (API/HTTP contract, CLI stdout/stderr/exit code, public function return/error, event payload, DB state, dataset checksum) — not private helper call counts.
2. **Do not mirror the implementation.** Combine:
   - **Golden / characterization cases** (including quirky legacy behavior and exact error messages).
   - **Invariant / property tests** (conservation laws, idempotence, roundtrips, bounds, determinism).
   - **Differential tests** (same inputs through old and new, comparing outputs *and* exceptions).
   - **Security / migration tests** when applicable.
3. **Mandatory negative control:** Deliberately mutate one critical rule (e.g., flip a shipping fee, rounding mode, or auth check) and confirm the oracle **fails**. Record what you mutated and the failure output. An oracle that cannot fail proves nothing.
4. **Control nondeterminism explicitly:** Inject clocks, freeze timezones/locale, seed RNGs, replace UUIDs with deterministic IDs, stub external HTTP/network via record-replay. Normalize *only* explicitly listed transient fields — never mask entire payloads.
5. **Flaky = broken:** Never wrap flaky tests in retries. Fix the nondeterminism or quarantine and record why.
6. **Checksums inside benchmarks:** Every benchmark run must validate output correctness (SHA256 or contract check) before recording timing.

## 5. Differential Discrepancy Triage

Every difference between `old` and `new` must land in exactly one bucket:

| Bucket | Meaning | Required action |
|---|---|---|
| `equivalent-normalized` | Diff only in documented transient field (timestamp, UUID, unordered set) | Record normalizer rule; do not broaden to hide real diffs. |
| `approved-change` | Intentional improvement or stricter validation | Record `K-xxx`, rationale, approval, and updated new oracle. |
| `regression` | New core is wrong | Fix new core. Do not change the oracle. |
| `oracle-bug` | Old expectation/test itself was wrong | Keep old evidence, explain, get approval, record change. |
| `unknown` | Not yet explained | **Hard blocker.** Do not ship or sign proof. |

## 6. Three-Layer Static Firewall (Honest Limits)

Define `forbidden_modules` (module prefixes for Python AST and JS/TS import inspection) and `forbidden_patterns` (plain substrings or `re:<regex>` for all languages) in `.dre/config.json`:
- Python AST checks catch direct imports, aliases (`import legacy as old`), relative imports (`from . import legacy`), `importlib.import_module(...)` (including aliased calls and constant-folded `"leg" + "acy"` strings), `__import__(...)`, `importlib.util.spec_from_file_location(...)`, `runpy`, `sys.modules[...]`, `getattr(..., "import_module")`, and `exec`/`eval`.
- JS/TS static checks strip comments safely and parse ESM `import`/`export ... from`, side-effect `import`, CommonJS `require(...)` (including aliases, `module.require`, `createRequire`, and constant-folded concatenations), dynamic `import(...)`, relative paths (`../legacy_billing`), and `eval`/`new Function`.
- **Other languages (Go, Rust, Java) — tested `forbidden_patterns` recipes (NOT built-in AST parsers):** DRE does *not* yet ship comment-safe AST/import parsers for Go, Rust, or Java (those remain on `ROADMAP.md`). Until then, add regex rules via `re:` in `core.forbidden_patterns` (verified by unit tests in `tests/test_dre_cli.py`):
  - **Go:** `"re:^\\s*(?:import\\s+(?:[A-Za-z_][A-Za-z0-9_]*\\s+)?|\\s*(?:[A-Za-z_][A-Za-z0-9_]*\\s+)?)\"[^\"]*legacy[^\"]*\""` (note: line-based regex; a string literal or comment matching the pattern can false-positive)
  - **Rust:** `"re:^\\s*(?:pub\\s+)?(?:use|extern\\s+crate)\\s+(?:crate::)?legacy\\b|\\blegacy::"` (note: string/comment false positives possible; pair with `cargo` workspace boundary checks)
  - **Java:** `"re:^\\s*import\\s+(?:static\\s+)?(?:[a-z0-9_]+\\.)*legacy(?:\\.|;)|\\b(?:[a-z0-9_]+\\.)*legacy\\.[A-Z]"` (note: line-based regex; not comment-aware)
- Run `python3 <skill-dir>/scripts/dre.py firewall` in CI and before every verification pass.
- **Honest limit:** Static analysis is **not** a runtime sandbox. It cannot guarantee catching arbitrary reflection, runtime-decoded strings, or cross-language subprocesses. Pair with runtime isolation and independent verifier review.

## 7. Command Execution Safety

- `dre.py` runs argv lists with `shell=False` by default.
- String commands are rejected unless `"shell": true` is explicitly set in the JSON entry **and** `--allow-shell` is passed on the CLI (recorded as `shell_used: true`).
- Run `dre.py audit-commands --strict` before executing unfamiliar `.dre/` configs (flags `shell: true`, `python3 -c`, `node -e`/`--eval`/`-p`, network one-liners like `urllib.request`/`fetch(`, file-write/delete one-liners like `write_text`/`fs.writeFileSync`, secret env refs, and `..` path escapes); `pack-verifier` prints the full audit at the top of `VERIFIER_TASK.md`.

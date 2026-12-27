# Security Policy

Thank you for helping keep `dre-skills` safe to install and audit.

## Supported Versions

| Version | Supported |
|---|---|
| `3.0.x` | Yes |
| `< 3.0` | No (upgrade to `3.0.x`) |

## Threat Model & Honest Limits

`dre-skills` is a zero-dependency bundle of `SKILL.md` agent instructions and a stdlib Python 3.10+ verification CLI. Key boundaries and known limits:

- **Command execution:** `dre.py` runs argv lists with `shell=False` by default. String commands fail unless BOTH `"shell": true` AND `--allow-shell` are provided (recorded as `shell_used: true`).
- **Command auditing:** `dre.py audit-commands --strict` flags `shell: true`, inline interpreters (`python3 -c`, `node -e` / `--eval` / `-p`, `deno eval`, `ruby/perl/php -e`), network tools/one-liners, file-write/delete one-liners, secret env references, and `..` path escapes.
- **Static firewall (NOT a sandbox):** Python AST + JS/TS ESM/CJS/dynamic `import()` + regex pattern checks catch common bypasses, including aliased imports and constant-folded strings, but static analysis cannot stop arbitrary reflection, obfuscated runtime decoding, or cross-language subprocesses. Pair with OS/container isolation and independent verification when running untrusted code.
- **Proof binding:** `dre.py proof` re-executes the required behavior commands at seal time (recorded logs/results are not trusted input) and hash-binds the exact source tree plus evidence; post-sign edits to code, oracle, or tests fail `check-proof`. `pack-verifier` excludes secret files/dirs and never follows symlinks.
- **Collusion limit:** No local CLI prevents a human and agent who actively collude to fabricate inputs or impersonate another reviewer. Verifier independence is attested (`--confirm-independent` + rerun transcript), not proven; role separation is identity-string separation. Proof shows the configured commands ran on the sealed tree — not that the commands are meaningful or the verifier is truly independent.

## Reporting a Vulnerability

*(Pre-publish notice: this repository has not been pushed publicly yet. Once published on GitHub, report vulnerabilities privately through GitHub Security Advisories on the repository rather than opening a public issue.)*

When reporting, please include:

1. Affected file(s) and command/invocation.
2. Minimal reproducible steps (e.g., a small temp fixture bypassing `firewall`, `audit-commands`, `proof`, `verify`, or `install.sh` / `install.ps1`).
3. Expected vs actual behavior and impact.
4. Whether you used default settings (`shell=False`) or explicit opt-in flags (`--allow-shell`).

We aim to acknowledge reports within **72 hours** and publish fixes with regression tests once confirmed.

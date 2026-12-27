# Roadmap & Good First Issues

`dre-skills` stays intentionally small, zero-dependency, and honest. Priorities are ordered by real-world rescue leverage.

## Near-Term (v3.1)

- **Blinded multi-model LLM ablation:** Run standardized rescue prompts across multiple coding agents/models on 3–5 fresh messy modules (Python + TypeScript) and report full distributions — including failures and neutral results — alongside the current deterministic fixture ablation.
- **Language firewall adapters:** Add built-in comment-safe import firewall parsers for Go, Rust, and Java/Kotlin (currently covered only by tested line-based `re:` `forbidden_patterns` recipes documented in `skills/dre/references/safety-and-oracles.md`).
- **Rich JS/TS starter execution:** Support seamless out-of-the-box execution helpers for `.tsx` and TypeScript projects using `enum`/parameter properties via detected `tsx`/`vitest`/`node --experimental-strip-types`.
- **Single-command CI report:** Emit optional Markdown PR summary comments directly from `proof.json` (showing neutral, slower, and `NOT_YET` results prominently).

## Longer-Term (v4.x)

- **Optional runtime-isolation recipe:** Document reproducible Docker / bubblewrap / sandbox profiles to pair with the static import firewall when verifying untrusted repos.
- **Replay-fixture generator:** Lightweight stdlib HTTP/CLI record-replay helper for characterization testing side-effecting seams.
- **Expanded multi-language case studies:** Add a reproducible real-world TypeScript service rescue (including honest mixed metrics).

## Good First Issues

If you want to contribute without touching core proof verification logic:

1. **Add a Go or Rust stack-hint detector** in `skills/dre/scripts/dre_cli/scan.py` (with unit tests using temp fixtures).
2. **Add a JS/TS starter fixture test for CJS `module.exports`** in `tests/test_jsts.py` covering nested directories and semantic mutation.
3. **Add stack profile examples** to `skills/dre/references/profiles.md` (e.g., Django/FastAPI migrations, Next.js App Router, CLI exit-code golden tests).
4. **Improve `doctor` diagnostics** for edge cases (missing `node`, read-only repo, detached HEAD, stale archive path).
5. **Contribute an anonymized real-world trial report** to `examples/EVIDENCE.md` — especially neutral, mixed, or `ABANDONED` rescues.
6. **Add a Windows PowerShell test script** validating `install.ps1` `-Project` and `-NoDeps` flags locally.

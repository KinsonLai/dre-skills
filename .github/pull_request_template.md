## Summary

Describe the change and the concrete rescue/safety problem it addresses.

## Evidence (Honest Results Required)

Include neutral, flat, slower, or inconclusive results if any — do not omit regressions.

## Checklist

- [ ] Keeps zero third-party dependencies (Python 3.10+ stdlib / POSIX bash / PowerShell only)
- [ ] Skills stay portable (`SKILL.md` frontmatter valid, `<= 250` lines)
- [ ] No private paths, credentials, tokens, or PII included
- [ ] `python3 scripts/validate_skills.py` passes
- [ ] `python3 -m unittest discover -s tests -v` passes (report duration)
- [ ] If `assets/` changed, mirrored cleanly into `docs/assets/` with zero `../` escapes in `docs/`
- [ ] If `dre.py` / `dre_cli/` / `starter_templates/` changed, added regression tests and confirmed proof/firewall/audit guardrails still hold

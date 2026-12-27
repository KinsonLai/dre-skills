# Stack Profiles (Adapters)

DRE's safety rules, modes, and proof logic stay the same across stacks. Only the **adapters** change. For any stack, answer eight questions:
1. Core paths (domain rules / state ownership) vs non-core wiring
2. Public seams pinned by the oracle
3. Commands for `baseline_old`, `baseline_new`, `differential` (+ `security`/`migration`)
4. Benchmark workload, metrics, and correctness checksum
5. Structure metrics (identical rules old & new)
6. Extension drills (1–3 real unimplemented backlog changes)
7. Migration / rollback strategy
8. Security / privacy sanitization

| Stack | Typical Core | Seams | Speed Metrics | Good Extension Drill |
|---|---|---|---|---|
| **Web / API** | Domain/use-case rules, state machine, pricing, permissions | HTTP status/body/headers, OpenAPI schema, events, DB invariants | p50/p95/p99, RPS, cold start, error rate | New endpoint, tenant rule, coupon, or event type |
| **CLI / Tool** | Command semantics, transforms, exit codes | stdout/stderr, exit code, output file tree + hashes | End-to-end time, startup/import, peak memory | New subcommand, flag, or backward-compat format |
| **Library / SDK** | Public API semantics, error contracts, lifecycle | Signatures, return/raise, semver compat, property tests | Micro + realistic call-sequence workload, allocs | New option/overload/protocol version |
| **Frontend / UI** | State/domain logic, form validation, routing rules | Semantic DOM / a11y tree, user events, network payloads | Interaction latency, bundle size, hydration, long tasks | New flow, field, role rule, or payment option |
| **Data / ETL** | Transform rules, schema, idempotence, watermarks | Input/output datasets, row counts, checksums, partitions | Rows/s, bytes/s, backfill time, peak memory | New column, source, rule, or partition strategy |
| **ML / LLM** | Feature/prompt/parser/guardrail/fallback policy | Eval dataset, JSON schema, quality score, safety refusal rate | Latency, token/GPU cost, **plus quality (mandatory)** | New model, parser, tool, or safety rule |
| **Infra / IaC** | Desired-state reconciliation, policy, resource graph | Plan/dry-run output, state roundtrip, drift/policy checks | Plan/apply time, API calls, cost | New resource, policy, env, or region |

### Stack-Specific Traps

- **Web/API:** Mocked DBs hide missing transactions, race conditions, and row-count checks. Test concurrency/idempotency and real constraints where state matters.
- **Frontend:** Do not pin brittle CSS classes or raw div trees; pin semantic roles, accessible names, state transitions, and network contracts.
- **Data/ETL:** Never rely on 10-row toys; use sanitized production-like slices (edge nulls, duplicates, late arrivals, unicode, timezones).
- **ML/LLM:** Quality and safety refusal rate are part of behavioral parity — never prove speed alone. Pin model version, temperature, and seed, or report distributions over multiple samples.
- **CLI:** Pin cwd, temp dir, locale, timezone, and path separators.

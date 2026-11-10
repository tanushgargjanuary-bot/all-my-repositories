# Limitations, Risks and Mitigations

1. Scope can consume more time than it saves. Require a real use case, owner and success measure before adding a subsystem.
2. Every module and integration adds maintenance and security exposure. Track usage, reliability, cost and maintenance; retire low-value features.
3. Provider APIs differ in permissions, rate limits and supported operations. Expose adapter limits; do not promise uniform behaviour.
4. Cached observations and summaries become stale. Use timestamps, freshness policies and visible outdated states.
5. Agents can misunderstand, duplicate work or report false success. Use structured tasks, isolation and independent verification.
6. External content can inject malicious instructions. Treat it as untrusted data and enforce policy outside the LLM.
7. Connected accounts may have broad access. Use separate identities, short-lived credentials and resource/action scopes.
8. Data copies can drift or expose sensitive information. Define one authority per data type and minimise copies.
9. Providers can fail or change APIs. Use adapter isolation, contract tests, health checks and graceful degradation.
10. Concurrent actors can conflict. Use locks, optimistic concurrency and stale-state checks.
11. Backups may be incomplete or unusable. Test restoration and document recovery objectives.
12. AI, API and storage costs can grow. Use budgets, quotas, usage records and alerts.

## Technical limits
- GitHub access does not imply access to other providers or local files.
- A registry does not provide source code unless a separate authorised process retrieves it.
- GitHub Actions credentials do not automatically grant cross-repository access.
- Scanners cannot guarantee detection of all secrets or vulnerabilities.
- Sandboxes reduce risk but do not eliminate it.
- Provider APIs may not expose all settings or historical data.
- A modular monolith still needs strict boundaries and tests.

## Current implementation limits
- No application code or operational database exists.
- No policy engine is implemented.
- No live resource discovery or synchronisation is implemented.
- No agent is registered or granted execution authority.
- No backup or restore process is implemented.
- The inventory is a dated discovery snapshot, not a live complete inventory.

## Decision rule
Record what is supported, what is not, what evidence exists and what must happen before enabling a capability. Do not hide limitations behind optimistic wording.

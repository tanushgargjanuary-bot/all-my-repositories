# ADR 0005: Evidence-backed project intelligence

## Status
Accepted

## Context
Project summaries become unsafe when generated assumptions look like facts.
Repository metadata cannot establish architecture, test health, security posture
or project purpose.

## Decision
Build profiles from registry observations. Label claims verified, observed,
inferred, unknown or outdated. Link observed claims to evidence with source,
time, payload hash and optional revision. Unsupported fields stay unknown.

Store operator knowledge as typed, attributed records with evidence references.
Represent project links with explicit relationship types.

## Alternatives
- Free-form AI summaries: rejected because claims are difficult to audit.
- Source-code scanning in this phase: deferred until read-only source access and
  data handling contracts exist.
- Distributed database: rejected until measured single-host limits justify it.

## Consequences
Profiles are conservative and may contain many unknown fields. This is intentional.
SQLite remains a single-host store. Author authentication and database protection
remain host responsibilities.

## Security impact
No new provider permissions or write operations are introduced. Knowledge author
identity is attribution only until a trusted host supplies authentication.

# Phase 3 — Project Intelligence and Knowledge

## Scope
Phase 3 adds deterministic, evidence-backed profiles and a local knowledge store.
It consumes registry snapshots. It does not fetch source code, call an LLM, modify
provider resources or infer project purpose from a name.

## Claim states
- **Verified:** confirmed by an explicitly trusted verification process. The current builder does not issue this state.
- **Observed:** directly present in a source observation.
- **Inferred:** derived from other claims. The current deterministic builder does not create inferred claims yet.
- **Unknown:** no adequate evidence exists.
- **Outdated:** evidence is outside the freshness window or has a future timestamp.

Observed claims link to evidence with source URL, observation time, payload hash and
optional source revision. A hash identifies the observed payload. It does not prove
that the payload is true.

## Profile coverage
The initial profile reports description, default branch, archived state, visibility
and classification from registry metadata. It marks project purpose, architecture,
test health and security health as unknown. Metadata alone cannot establish these facts.

The builder accepts a registry row. It does not perform network access. The caller
must refresh discovery separately and pass the latest row. Stale observations are
never presented as current.

## Knowledge
The SQLite store supports decision, investigation, lesson and failure entries.
Entries record creator, timestamp and evidence references. Evidence must belong to
the same resource. Typed relationships include dependency, related, duplicate,
replacement and blocker links.

The store does not yet implement editing, deletion, retention, conflict resolution,
full-text search, schema migrations or multi-host concurrency. Protect and back up
the database. It is not tamper-proof against a privileged operator.

## Security and trust boundaries
- No credentials are stored and no provider API is called.
- No source code is fetched.
- No LLM output is accepted as verified evidence.
- The caller must protect the database and authenticate the knowledge author.
- Creator fields are attribution data, not authentication.
- Relationships accept resource IDs without checking registry existence. Callers
  must validate both endpoints against the trusted registry.
- Profiles are snapshots. Rebuild them after discovery refresh.

## Tests
Run `PYTHONPATH=src python -m unittest discover -s tests -v`.

## Not included
Source-tree and dependency scanning, CI/test health analysis, security scanning,
portfolio ranking, CLI workflows, automatic refresh and agent-generated summaries.

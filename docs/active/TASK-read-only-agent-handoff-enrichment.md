# Active Task Record

## Identity
- **Task ID:** read-only-agent-handoff-enrichment
- **Title:** Enrich source context packets with evidence-backed project and validation signals
- **Status:** In progress
- **Started:** 2026-12-04
- **Authoritative branch:** main

## Outcome
Improve the existing bounded source inspection so a read-only agent receives useful project structure, language/manifests, CI workflow evidence and declared test commands. Do not execute repository code or treat configuration as proof of a passing test.

## Scope
- Derive project signals from the already bounded immutable-revision snapshot.
- Extract declared test commands from inspected CI workflows and supported package scripts.
- Include CI configuration evidence and explicit runtime/CI unknowns in the context packet.
- Preserve evidence hashes, redaction and explicit no-authority semantics.
- Add tests and update operator docs after verification.

## Excluded
- Executing repository code or test commands.
- Installing dependencies.
- Querying live CI state or asserting a workflow passed.
- Granting access or creating agent credentials.
- Adding a hosted agent runtime or dashboard.

## Acceptance criteria
- [ ] Language, manifest, test-path and CI-workflow signals are deterministic.
- [ ] Test commands are extracted only from inspected declarations.
- [ ] Context packets identify CI configuration evidence separately from live CI status.
- [ ] Packet remains bounded, revision-pinned, redacted and permission-free.
- [ ] Tests and CI pass on the exact final main SHA.

## Verification
Pending.

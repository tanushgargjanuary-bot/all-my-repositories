# Operating Rules

## Hygiene
- Keep one clear home for each project and resource.
- Keep source data, platform data and derived knowledge distinct.
- Do not duplicate source files without a defined need and provenance.
- Exclude credentials, private keys, local state, caches and generated build outputs.
- Use stable IDs and explicit ownership.

## Security
- Default to deny when authorisation is unclear.
- Enforce policy outside the LLM.
- Use least-privilege identities and separate read/write credentials.
- Treat imported content as untrusted data.
- Never expose secrets to agents or logs.
- Require approval for high-risk external writes.
- Do not execute untrusted project code during discovery.

## Reliability
- Validate inputs and schemas.
- Use timeouts, bounded retries and cancellation.
- Make operations idempotent where possible.
- Detect stale state and concurrent changes.
- Preserve last known-good data.
- Do not report partial operations as complete.
- Record evidence for important outcomes.

## Engineering
- Use modular boundaries and versioned contracts.
- Keep provider logic in adapters.
- Add tests for normal, failure and security paths.
- Use migrations for persistent schema changes.
- Pin CI actions and minimise workflow permissions.
- Avoid infrastructure without a measured need.

## Change management
Inspect before editing. Keep changes within task scope. Document meaningful decisions and behaviour changes. Review diffs and test results. Never merge, deploy to production, delete resources or change security settings without required human approval.

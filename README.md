# ODP Core

Initial technical foundation for the Personal Digital Operations Platform.

## Current capabilities
- Validated environment configuration.
- Typed actor, resource, task grant, approval and action models.
- Deterministic deny-by-default policy engine.
- Resource, action, actor, data-class, expiry and cost checks.
- Exact-request human approval checks for actions outside the automatic read/local-draft allowlist.
- Authorization wrapper that audits both allowed and denied decisions.
- Standard-library unit tests.
- Minimal GitHub Actions CI with read-only repository permissions.

## Run tests
```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Security limits
This is an initial local policy core, not a production security service.
- Grants and consumed approvals are in memory. Restarting the process loses them.
- The trusted approver list is supplied by application configuration. Identity authentication is not implemented.
- Approval digests must come from a trusted application layer that canonicalises the exact action payload.
- The in-memory audit sink is not durable or tamper-resistant.
- No external adapter executes actions yet. Integrations must call the authorization gate before every write.
- Restricted data is blocked from this general-purpose task engine.
- No secret manager, database, network server or agent runtime is included.

Do not connect production credentials or grant production write access at this stage.

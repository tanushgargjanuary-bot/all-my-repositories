# ADR 0007: Approval exemptions are defined in code, never in data

**Status:** Accepted — 2026-12-01
**Supersedes nothing. Extends [ADR 0003](0003-human-approval-for-high-risk-actions.md).**

## Context

ADR 0003 requires a fresh, single-use, exact-match human approval before any high-risk
action (`merge`, `deploy_production`, `delete_resource`, `change_permissions`,
`change_security_settings`, `modify_external`, …).

Two authorisers implement that rule:

- `policy.py` (`PolicyEngine`), the original in-memory engine, which decides approval
  exemption from a module constant `AUTOMATIC_ACTIONS`;
- `secure_authorizer.py` (`SecureAuthorizer`), the durable engine that reads grants,
  resources and signed approvals from `SecurityStore`.

When the durable engine was written, the exemption list moved into the grant record:

```json
{"automatic_actions": ["read_metadata"], ...}
```

That was intended as an opt-in: a grant for a read-only task declares that
`read_metadata` may run without approval. It has a fatal property, though. The set of
actions that *can* be exempted became data, and data can be written. Anything that can
insert a grant row — a migration, an importer, a future HTTP layer, a compromised
process — could write `"automatic_actions": ["change_permissions"]` and the approval
gate would step aside. Demonstrated before the fix:

```
grant(actions=["change_permissions"], automatic_actions=["change_permissions"])
→ authorize(..., approval=None) → ALLOWED
```

The controls that must not be data-driven are exactly the ones an attacker would most
like to write.

## Decision

1. `models.AUTOMATIC_ACTIONS` is the single, code-defined set of actions that may run on
   a task grant alone: `read_metadata`, `read_source`, `local_analysis`, `create_draft`.
2. A grant may **opt in** to a subset of that set. A grant can never extend it.
   `SecureAuthorizer` intersects the grant's list with the constant, and an action
   outside the intersection always requires approval.
3. `SecurityStore.put_grant` refuses to store a grant that names any other action in
   `automatic_actions`, so the bad state cannot be written through the public API.
4. Both authorisers import the same constant, so the two implementations cannot drift on
   this rule.

## Consequences

- Grant data can no longer lift an approval requirement. The worst a malicious grant can
  do on this axis is exempt a read of metadata — which it could already do by design.
- A future action needs a deliberate code change (and a review) before it can ever run
  without approval. That is the intended friction.
- Grants written by older builds that declare an unsafe exemption still fail closed:
  the authoriser requires approval; `put_grant` would reject the row on rewrite.
- The exemptions remain observable: the effective set is
  `grant.automatic_actions ∩ AUTOMATIC_ACTIONS` and can be logged or reported.

## Verification

- `tests/test_durable_security.py::test_grant_cannot_exempt_a_high_risk_action_from_approval`
  inserts a hostile grant row directly with SQL (bypassing `put_grant`) and asserts
  `approval_required`.
- `tests/test_durable_security.py::test_grant_write_rejects_an_unsafe_automatic_action`
  asserts the write is refused.
- `tests/test_durable_security.py::test_automatic_action_needs_no_approval` asserts the
  intended opt-in still works.

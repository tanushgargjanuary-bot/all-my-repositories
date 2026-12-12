# ADR 0009: Owner approval policy change and governed promotion

- Status: Accepted
- Date: 2026-12-05
- Supersedes the approval matrix in ADR 0003 for the actions listed below.

## Context

ADR 0003 required fresh human approval for merge, deployment, deletion,
permission changes and security-setting changes. The owner reviewed this and made
a scoped decision:

> "I don't need the brake, because I can't read merges, but repository deletion
> should be in my hand. I don't care about permission changes and you don't need
> deployment approval from me."

The owner also asked for the repository to control other repositories more
powerfully. The existing fleet workflows had a concrete safety defect: they
called `gh pr merge --auto` immediately and used bare `git push --force`, so any
change they produced was merged without checks, without any record, and could
overwrite another writer.

Keeping the old approval gate would not have prevented bad merges (the owner
cannot review diffs) and would only have added friction. Removing all controls
would increase damage. The decision is therefore to **delegate the action but
govern it**.

## Decision

1. `AUTOMATIC_ACTIONS` now includes `MERGE`, `DEPLOY_PRODUCTION`,
   `CHANGE_PERMISSIONS`, `CHANGE_SECURITY_SETTINGS`, `CREATE_BRANCH`,
   `CREATE_PULL_REQUEST` and `MODIFY_EXTERNAL`.
2. `OWNER_RESERVED_ACTIONS` contains `DELETE_RESOURCE` only. It is excluded from
   `AUTOMATIC_ACTIONS` in both the policy engine and the durable authorizer, and
   `SecurityStore.put_grant` refuses to exempt it. Deletion remains
   human-approved regardless of grant content.
3. Delegation does not widen scope: a task grant must still name the exact
   action and resource, data class, expiry and budget.
4. A new decision layer, `odp_core.promotion`, governs automated merges. It fails
   closed and requires: repository present in `registry/policy/merge.json`
   (empty by default), a held lease, an open non-draft PR, known-and-mergeable
   state, all checks successful, and an unchanged protected base revision. "No
   checks configured" is rejected, not treated as success.
5. Fleet workflows no longer call `gh pr merge` or bare `git push --force`. They
   open a PR and record why no merge happened. `tools/check_workflow_safety.py`
   fails CI if either is reintroduced.

## Alternatives

- **Keep approval for everything.** Rejected: the owner cannot review diffs, so
  the gate adds friction without adding safety.
- **Remove approval and keep `gh pr merge --auto`.** Rejected: no checks win, no
  receipt, and a possible overwrite of another writer.
- **Delegate deletion too.** Rejected by the owner explicitly. Deletion is
  irreversible and one bad merge cannot undo it.
- **Approve merges by an LLM reviewer instead of the owner.** Rejected: the
  policy is deterministic code, not a model judgement. An LLM may *report* a
  review, but it cannot grant authority.

## Consequences

Benefits: automation can finish routine work (merge a passing, leased PR) without
the owner reading diffs; every action leaves a receipt; two chats cannot collide;
force-push cannot silently destroy another writer's branch; deletion stays a
human decision.

Costs and risks: an allowlisted repository with passing checks can be merged
without the owner reading the change. This raises the value of tests and of the
"no checks = reject" rule. Merging a bot PR into a protected branch fast-forwards
whatever the bot produced, so the bot's own review quality is now a real control.

## Security impact

No control was removed without a replacement: approval on merge/deploy/permissions
was replaced by allowlist + lease + required passing checks + base-revision guard.
Deletion keeps a human approval. The audit trail (hash-chained store) and workflow
receipts remain.

## Revisit when

- The owner wants to re-require approval for a specific high-impact repository
  (do it by removing that repository from the merge allowlist).
- A hard sandbox for untrusted code exists; only then consider broader automation.
- Repository deletion needs delegation (it should not).

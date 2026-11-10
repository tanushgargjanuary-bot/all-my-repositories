# ADR 0003: Require human approval for high-risk actions

- Status: Accepted
- Date: 2026-11-10

## Context
Agents can misunderstand requests, follow malicious external instructions or act on stale data. External writes can cause data loss, disclosure or service disruption.

## Decision
Use deterministic policy checks for every external action. Require explicit human approval for merge, production deployment, deletion, permission changes, security-setting changes and other high-risk writes. Approval binds to the exact action and target.

## Alternatives
Let agents decide when approval is needed; permit broad autonomous execution; require approval for every read and local operation.

## Consequences
Benefits: limits agent-error impact and keeps owner authority explicit.
Costs: adds friction and requires clear approval and expiry handling.

## Revisit when
A narrow workflow has strong verification, bounded permissions, recovery and a documented low-risk case for pre-approval.

# Agent Operating Policy

## Registration
Each agent record defines stable ID, provider and runtime, model/version when available, declared capabilities and tools, allowed resource types and IDs, permitted actions, data classes, cost and rate limits, timeout and concurrency limits, owner, lifecycle status and last health check.

Registration does not grant broad access. Permissions are assigned separately.

## Task contract
Every task includes unique ID, objective, acceptance criteria, scope, allowed resources, assigned agent, required capabilities, allowed actions and data classes, input context and provenance, expected output, validation requirements, deadline, timeout, resource budget, approval requirements, status, evidence and failure details.

Missing or ambiguous scope blocks execution.

## Autonomy
Autonomy is assigned per action, not per agent:
1. Observe: read approved data.
2. Recommend: produce a plan.
3. Assist: make local or draft changes.
4. Execute: perform a specific approved action.
5. Bounded automation: repeat a narrow pre-approved workflow under fixed limits.

No agent receives blanket autonomous authority.

## Lifecycle
Validate task, resolve resource identity, check policy, assess risk, obtain approval, prepare isolated context, execute through adapters, verify independently, record evidence and close or escalate.

## Isolation and limits
Give each task a separate context and workspace. Enforce resource and action allowlists, timeouts, budgets, concurrency limits and cancellation. Do not share credentials with agents. Agents request actions through adapters.

## Conflicts
Prevent concurrent writes to the same resource unless designed for concurrency. Use locks or optimistic concurrency checks. Detect stale base revisions. Stop when another actor changes the target unexpectedly.

## Verification
Define verification before execution. Use schema validation, tests, expected diff checks, provider state reads or deployment health checks as appropriate. An agent statement is not verification evidence. Report partial success as partial success.

## Failure
Use bounded retries with backoff for transient failures. Do not retry non-idempotent writes blindly. Preserve last known-good state. Escalate permission errors, conflicts, policy denials, suspected compromise and ambiguous outcomes.

## Human authority
Only the owner or an explicitly authorised human can approve high-risk operations. Agents cannot approve their own actions, change policy, create broader credentials or bypass controls.

## Evaluation
Track verified success, failure rate, policy denials, cost, latency, rework and human override rate. Reduce permissions or disable unreliable agents.

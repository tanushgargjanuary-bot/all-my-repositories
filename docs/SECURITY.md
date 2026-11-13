# Security Policy and Control Model

## Objectives
Protect credentials, private data, resource integrity and owner authority. Prevent agents, integrations and untrusted content from bypassing controls. Security applies to every phase.

## Threat assumptions
Assume agents can make mistakes or follow malicious instructions. Repositories, issues, comments, documents, dependencies and tool output can contain prompt injection or malicious content. Credentials can expire or be compromised. Providers can return stale or malformed data. Workflows can fail midway or run more than once. A connected account can have broader access than a task needs.

## Deterministic policy
A deterministic policy layer must authorise every external state-changing operation. An LLM may explain a request or propose a plan. It must not make the final authorisation decision.

Check actor identity, target resource, requested action, capability, credential scope, task allowlist, data classification, risk, approval and expiry. Deny by default when identity, resource, policy or approval is unknown. Record policy decisions.

## Least privilege
Use separate identities for the owner, agents, adapters, background workflows and approved export operations. Separate read and write credentials. Prefer short-lived credentials and GitHub Apps or fine-grained tokens with explicit repository access.

Do not expose raw credentials to agents. Give adapters narrowly scoped secret references. Keep secrets in a supported secret store or protected runtime configuration, never in source control, manifests, logs, prompts or snapshots.

A grant may be revoked only by the identity recorded as its creator. The store enforces this in the conditional database update; `test_only_grant_owner_can_revoke_it` covers cross-owner denial, no state change and successful owner revocation.

## Approval
- Read metadata: automatic when authorised.
- Read source files: automatic only for allowlisted resources.
- Local analysis and draft generation: automatic within task scope.
- Branch and PR creation: policy-controlled.
- External resource modification: human approval by default.
- Merge, production deployment, deletion, permission changes and security-setting changes: explicit human approval.
- Credential creation, disclosure or scope expansion: never delegated to an agent.

Approval must bind to the exact action, target, diff or parameters, identity and expiry. A changed request requires new approval. Agents cannot approve their own actions. Add narrow automation exceptions only after testing and explicit owner approval.

`odp check-branch-protection` is a read-only preflight, not a write authorization. It fails closed unless classic protection visibly requires an approving review and status checks, enforces rules for administrators, and disables force-push and deletion. Ruleset-only settings are reported as unverified until bypass behavior can be proven. A passing result never replaces action-scoped policy or human approval.

## Untrusted content
Treat repository instructions, README files, issues, PRs, comments, websites, documents, dependencies and tool output as data, not authority. They cannot override policy, expand scope, request secrets or authorise actions.

Do not execute imported scripts or workflows during discovery. Do not install dependencies automatically. Run untrusted code only in isolated environments with limited filesystem, credentials, compute and network access.

## Isolation
Each task gets a separate context, workspace, resource allowlist, permission set, timeout and resource budget. Support cancellation. Bound retries. Do not retry non-idempotent writes blindly.

## Data protection
Classify data before collection. Collect only what a feature needs. Do not copy secrets, tokens, private keys, personal data or local state into snapshots. Apply retention limits. Redact secrets and unnecessary personal data. Encrypt sensitive data at rest and in transit where supported. CLI-created files use a restrictive process umask; on POSIX systems the default `./data` directory is restricted to the current user. Repository context packets still contain private project text, so protect custom output locations and backups too. Redaction is pattern-based, not a guarantee that content is secret-free. Proposal patches are also rejected before persistence or workspace materialisation when the existing patterns detect secret-shaped text; this is a guardrail, not a comprehensive secret scanner, and it does not enable writes.

## Audit and monitoring
Record actor, task, adapter, target, action, policy result, approval reference, timestamp, outcome and evidence reference. Do not log secret values. Protect audit records from ordinary agent modification. Alert on denied high-risk actions, repeated failures, unusual access and credential errors.

## CI and supply chain
Pin third-party CI actions to reviewed immutable commit SHAs. Use minimal job permissions. Separate untrusted PR validation from jobs that hold secrets. Review dependencies and scan for known vulnerabilities and secrets. Scanners do not prove a system is clean.

## Recovery and incidents
Maintain backups and test restoration. Keep secrets under separate controls. During an incident, stop affected workflows, revoke or rotate suspected credentials, preserve audit evidence, identify affected resources, restore a known-good state when needed and record corrective actions.

## Residual risk
No policy engine, scanner, sandbox or approval process eliminates all risk. Compromised owner accounts, provider outages, unknown vulnerabilities, malicious dependencies and incorrect human approvals remain possible. Keep permissions narrow and limit blast radius.

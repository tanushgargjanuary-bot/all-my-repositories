# Security Threat Model

**Scope:** Current local single-user Python application and its intended extension to provider integrations and AI-agent workflows.  
**Status:** Working threat model, not an independent security certification.

## 1. Assets

- Provider credentials and authentication tokens.
- HMAC approval keys and durable grants.
- Private repository and local filesystem metadata.
- Resource registry and observation history.
- Project knowledge and evidence.
- Agent task inputs and outputs.
- Approval records and audit events.
- SQLite databases and backup snapshots.
- External provider resources that future adapters may modify.

## 2. Trust boundaries

1. Owner or operator to local CLI.
2. Trusted host authenticator to application principal.
3. Application core to provider adapter.
4. Provider API to adapter response parser.
5. External repository/document content to an AI model.
6. Agent runtime to action executor.
7. Application process to SQLite files and backups.
8. Local host to external provider network.

The CLI currently runs with local OS permissions. It is not a network authentication boundary.

## 3. Threat actors and failure sources

- Malicious or compromised AI agent.
- Prompt injection in README, issue, PR, comment, file or tool output.
- Compromised provider token.
- Malicious repository content.
- Malformed or hostile API response.
- Accidental operator error.
- Stale or incorrect cached state.
- Provider outage, timeout or rate limiting.
- Local malware or another process with filesystem access.
- Privileged local user or database administrator.
- Dependency or CI supply-chain compromise.

## 4. Main threats and controls

| Threat | Impact | Current or required control | Residual risk |
|---|---|---|---|
| Token leakage | Account compromise | Runtime environment variable; never log token; least privilege | Host process and environment remain sensitive |
| Prompt injection | Agent requests unsafe actions | Treat external text as data; deterministic policy outside LLM | Model may still produce unsafe proposals |
| Unauthorised action | External resource modification | Deny-by-default policy and approval foundations | Production identity and write adapters are not ready |
| Wrong actor identity | Privilege escalation | Principal must come from trusted host authenticator | Host authentication is not implemented here |
| Malformed provider payload | Crash or corrupt records | Strict contract validation and defensive parsing | Adapter bugs and untested payload shapes remain |
| Partial scan treated as complete | False deletion or stale inventory | Explicit partial state; preserve last known-good state | Future reconciliation logic must enforce this |
| Duplicate resource identity | Data corruption or wrong target | Stable native IDs; collisions fail closed | Provider identity changes may need manual resolution |
| External action timeout | Duplicate side effect | Reconcile provider state before retry | Provider-side idempotency may be unavailable |
| Stuck or malicious adapter | Resource exhaustion | Cooperative timeout and bounded API calls | No hard process sandbox |
| Database theft | Private data exposure | OS permissions and encrypted storage | Local host compromise can bypass these |
| Backup exposure | Historical secret/data exposure | Protect backup directories; no secrets in backup manifests | Backups contain sensitive operational records |
| Audit tampering | Loss of accountability | Hash-chained audit records | Privileged DB admin can alter local data and recompute chain |
| Supply-chain compromise | Code execution or data theft | Pin CI actions; review dependencies; no automatic dependency install | No full SBOM/signature verification pipeline |
| Cross-store inconsistency | Incorrect task or grant state | Read-only consistency checks and operator reconciliation | No distributed transaction across SQLite stores |

## 5. Required security invariants

- Unknown identity, resource, permission or approval means deny.
- LLM output never authorises an operation.
- Agents never receive unrestricted provider credentials.
- Provider credentials are scoped to the task and resource where possible.
- No secret values in logs, prompts, source control, manifests or normal exports.
- External content is untrusted. It cannot modify system policy.
- Discovery does not write to providers.
- Partial discovery never implies deletion.
- A timed-out external write is not blindly retried.
- High-risk actions require explicit human approval.
- All state-changing actions have an audit record and independent verification.
- Production writes remain disabled until required controls are implemented and reviewed.

## 6. Current security gaps

- No production authentication provider or session management.
- No protected HMAC key storage or rotation service.
- No production secret manager.
- No hardened process/container sandbox for untrusted agent code.
- No production provider write adapter.
- No multi-host coordination or distributed lock service.
- No external immutable audit checkpoint.
- No complete incident response, credential rotation or recovery automation.
- Local filesystem discovery remains subject to filesystem race conditions.
- The GitHub client is read-only but currently limited by an explicit allowlist.
- No independent security assessment has been completed.

## 7. Security review checklist for new features

- What is the asset?
- Who can invoke the feature?
- What identity proves the caller?
- What resource and action scopes apply?
- What untrusted input is processed?
- Can input influence paths, URLs, SQL, shell commands or tool selection?
- Can a secret enter logs, prompts or stored metadata?
- What happens on timeout, partial success or retry?
- Is the operation idempotent?
- Is approval required?
- Is the result independently verified?
- What is audited?
- How can the feature be disabled or recovered?
- What tests demonstrate denial and failure behaviour?

## 8. Incident response minimum

If a token or key may be exposed:
1. Stop the affected process and disable the integration.
2. Revoke or rotate the credential at its issuing provider.
3. Inspect audit and provider activity.
4. Identify affected resources and time window.
5. Restore from a known-good backup only after validating it.
6. Record the incident, cause and corrective actions.
7. Re-enable only after scope and controls are reviewed.

Do not paste the exposed credential into an issue or chat while investigating.

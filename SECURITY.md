# Security Policy

## Supported versions

Security fixes apply to the latest code on the default branch (`main`). Older snapshots and archived branches do not receive security fixes.

## Reporting a vulnerability

**Do not publish credentials, exploit details, or unpatched vulnerability reports in public issues or pull requests.**

Use GitHub's **Security** tab and select **Report a vulnerability** when private vulnerability reporting is enabled for this repository. If private reporting is unavailable, contact the repository owner via their GitHub profile to request a private channel without including exploit details in the initial message.

Please include:
- the affected path, workflow, or component;
- potential impact;
- minimal reproduction steps or safe proof of concept.

Do not include real user data, private repository contents, or live credentials.

## Credential exposure

If a token, key, or secret may have been committed or logged:
1. Revoke or rotate it immediately.
2. Do not assume removing it from the latest commit is sufficient — it may persist in Git history, forks, logs, or clones.
3. Review audit logs and affected services for unauthorized use.

## Scope and expectations

- Do not access, modify, or delete data that does not belong to you.
- Do not disrupt services or perform denial-of-service testing.
- Do not use social engineering or physical attacks.
- Allow reasonable time for investigation and remediation before public disclosure.

This policy does not commit to a specific response SLA or bug bounty program.

## Architecture and internal controls

For the repository's internal security model, least-privilege rules, and approval matrix, see [docs/SECURITY.md](docs/SECURITY.md).

# Data Governance

## Authority
| Data | Authority | Platform role |
|---|---|---|
| Source code and Git history | Original provider | Reference or approved snapshot |
| Repository metadata | Original provider | Cached observation with timestamp |
| Platform resource identity | Platform | Authoritative internal registry |
| Policies and configuration | Platform owner | Authoritative, versioned records |
| Tasks and approvals | Platform | Operational records |
| Summaries and inferences | Platform | Derived records with provenance |
| Deployment and workflow state | External provider | Time-bound observations |
| Audit events | Platform | Protected operational history |

When sources disagree, use the declared authority. Never replace provider facts with generated summaries.

## Classification
- Public: intended for public access.
- Internal: non-public operational information.
- Confidential: private project data, business information or sensitive records.
- Restricted: credentials, private keys, authentication material and highly sensitive personal data.

Restricted data must not enter ordinary agent context, project snapshots or logs. Prefer secret references and purpose-limited access.

## Provenance
Important observations and claims should record stable record ID, source provider and reference, collection time, source revision or event ID, last verification time, verification state, confidence for inferences, and expiry or refresh policy.

Use states: verified, observed, inferred, unknown and outdated. Never label an inference as verified.

## Freshness
Define freshness by data type. Expired observations remain historical evidence. Do not present them as current state.

## Minimisation and retention
Collect only fields needed for a defined feature. Avoid copying full external records when a stable reference is enough. Set retention periods by data type. Remove or aggregate expired operational data when safe. Preserve audit evidence under a documented rule. Do not retain secrets in historical records.

## Integrity
Validate records against versioned schemas. Reject malformed input. Record schema versions. Use explicit migrations and backups before changing persistent formats. Use stable IDs, not display names or URLs alone.

## Export and deletion
Define how platform data can be exported and deleted. Account for derived copies, indexes, caches and backups. If backups cannot support selective deletion, document the expiry window and access controls.

## Uncertainty
If ownership, classification, provenance or retention is unknown, minimise collection and block high-risk actions until resolved.

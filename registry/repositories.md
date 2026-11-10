# Repository Registry

This file contains a dated discovery snapshot. It is not a live inventory. It does not grant permission to access, mirror or modify any source repository.

## Security and scope
The hub is private. Private metadata may be stored here only when needed for an approved feature. Do not expose this file or its contents in public outputs.

- Original repositories remain authoritative.
- Discovery does not imply approval to mirror.
- Every source remains disabled until explicitly approved.
- Record source identity, visibility, default branch and observation time.
- Do not store credentials, private keys, tokens, local state or personal data.
- Large repositories and repositories using LFS or submodules need explicit review.
- Import and export are separate capabilities with separate credentials.

## Registry schema direction
A future machine-readable registry should define stable platform resource ID, provider and provider-native ID, canonical URL, resource type, visibility, data classification, enabled state, approved capabilities, sync mode, verified default branch, observation time, include/exclude rules, size limits, special Git features, approval reference and last successful observation.

Modes, when sync is implemented:
- catalog-only: metadata and link only.
- read-only-mirror: approved source files are imported.
- agent-editable: changes may be proposed upstream by PR after validation.

No source is enabled by this document.

## Inventory snapshot
Snapshot captured 2026-11-10 from repositories visible to the connected GitHub account at that time. Sizes are GitHub-reported KB, not exact checkout sizes. This snapshot may be incomplete or stale. Refresh it before decisions.

| Enabled | Repository | Default branch | Size KB | Notes |
|---|---|---|---:|---|
| no | delivery-delay-predictor | main | 7 | Candidate |
| no | freesoundfinder | main | 9 | Candidate |
| no | 1st-ever-python-project-Calculator- | main | 7 | Legacy learning project |
| no | 2nd-python-project---Word-Counter | main | 7 | Legacy learning project |
| no | 3rd-python-project---random-number-guessing-game | main | 6 | Legacy learning project |
| no | 4th-python-project---word-frequency-from-text-file | main | 9 | Legacy learning project |
| no | simple-chatbot | main | 7 | Candidate |
| no | JEE-Tutor-Arjun | main | 149 | Candidate |
| no | hara-baingan-ticket-router | main | 38 | Candidate |
| no | ai-projects | main | 1 | Likely index repository |
| no | G0DM0D3-tanush | main | 571 | Candidate |
| no | ai-students-study-impact-data-analysis | main | 1522 | Candidate |
| no | LLM-Evaluation-Portfolio | main | 223 | Candidate |
| no | JARVIS-v1 | main | 271 | Candidate |
| no | youtube-automation-pipeline | main | 202366 | Very large; exclude from pilot |
| no | quoteguard | main | 12 | Candidate |
| no | antigravity-cua | main | 22 | Candidate |
| no | task-runner | main | 8 | Candidate |
| no | achithon-2026-syntaxis-team-9-11- | main | 923 | Check ownership/context |
| no | token-saver | main | 54 | Candidate |
| no | ULTRON---AGI-like-JARVIS | main | 6208 | Candidate |
| no | SLM-Training | main | 13 | Candidate |
| no | Cybersecurity-Lab | main | 242 | Candidate |
| no | Agent-Universal-Devkit | main | 398 | Candidate |
| no | arcade | main | 0 | Empty or near-empty |

## Private inventory
Private repository names are intentionally not reproduced in this historical snapshot. Refresh the inventory through an authorised private discovery process when registry implementation begins.

## Next step
Define and validate a machine-readable registry schema. Do not enable sync as part of inventory refresh.

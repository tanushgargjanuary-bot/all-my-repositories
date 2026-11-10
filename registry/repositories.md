# Repository Registry

This is the source of truth for projects managed by this workspace. Every source is disabled until explicitly approved.

## Security notice

The hub is currently public. This public registry intentionally lists only public repositories. Private repository names and metadata are withheld until the hub is made private. Do not add private source details here before then.

## Rules

- Original repositories remain authoritative.
- Discovery does not imply approval to mirror.
- Sync is opt-in and must be approved per repository.
- Private source code and metadata require a private hub.
- Exclude credentials, .env files, private keys, tokens, local state, generated files and personal data.
- Large repositories and repositories using LFS or submodules need explicit review.
- Record the exact source SHA and timestamp for every successful import.
- Import and export are separate. Never force-push or overwrite upstream changes.

## Registry fields

Each approved entry must define: source full name, enabled flag, destination path, sync mode, verified default branch, include/exclude policy, size limit, special Git features, and approval note.

Modes: `catalog-only`, `read-only-mirror`, `agent-editable`.

## Public repository inventory

Snapshot captured 2026-11-10. Sizes are GitHub-reported KB, not exact checkout sizes. All entries are disabled and catalog-only.

| Enabled | Repository | Default branch | Size KB | Notes |
|---|---|---|---:|---|
| no | `delivery-delay-predictor` | main | 7 | Candidate |
| no | `freesoundfinder` | main | 9 | Candidate |
| no | `1st-ever-python-project-Calculator-` | main | 7 | Legacy learning project |
| no | `2nd-python-project---Word-Counter` | main | 7 | Legacy learning project |
| no | `3rd-python-project---random-number-guessing-game` | main | 6 | Legacy learning project |
| no | `4th-python-project---word-frequency-from-text-file` | main | 9 | Legacy learning project |
| no | `simple-chatbot` | main | 7 | Candidate |
| no | `JEE-Tutor-Arjun` | main | 149 | Candidate |
| no | `hara-baingan-ticket-router` | main | 38 | Candidate |
| no | `ai-projects` | main | 1 | Likely index repository |
| no | `G0DM0D3-tanush` | main | 571 | Candidate |
| no | `ai-students-study-impact-data-analysis` | main | 1522 | Candidate |
| no | `LLM-Evaluation-Portfolio` | main | 223 | Candidate |
| no | `JARVIS-v1` | main | 271 | Candidate |
| no | `youtube-automation-pipeline` | main | 202366 | Very large; exclude from pilot |
| no | `quoteguard` | main | 12 | Candidate |
| no | `antigravity-cua` | main | 22 | Candidate |
| no | `task-runner` | main | 8 | Candidate |
| no | `achithon-2026-syntaxis-team-9-11-` | main | 923 | Check ownership/context |
| no | `token-saver` | main | 54 | Candidate |
| no | `ULTRON---AGI-like-JARVIS` | main | 6208 | Candidate |
| no | `SLM-Training` | main | 13 | Candidate |
| no | `Cybersecurity-Lab` | main | 242 | Candidate |
| no | `Agent-Universal-Devkit` | main | 398 | Candidate |
| no | `arcade` | main | 0 | Empty or near-empty |

## Private repository inventory

Omitted from this public file. Re-run discovery after the hub is private. Do not infer that the public inventory is the complete account inventory.

## Next action

Make the hub private. Then refresh all source metadata, including private repositories, and classify each project before enabling any import.

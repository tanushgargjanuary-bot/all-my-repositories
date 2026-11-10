# Instructions for AI Agents

You are working in `all-my-repositories`, a central workspace for multiple independent GitHub repositories.

## Non-negotiable rules

1. Read `README.md`, `docs/ARCHITECTURE.md`, `docs/OPERATING_RULES.md`, and `registry/repositories.md` before acting.
2. Treat each directory under `projects/` as a separate project. Do not merge project architectures or conventions without a clear reason.
3. Original repositories are authoritative. This workspace is a working surface and index, not a replacement for originals.
4. Never assume a project is synchronised. Check its registry entry and recorded source revision.
5. Never copy or expose secrets, credentials, access tokens, private keys, `.env` files, personal data, or local machine state.
6. Do not use force-push, destructive resets, or automatic conflict resolution.
7. Do not edit registry sync permissions or enable a source repository unless the user explicitly requests it.
8. Do not alter original repositories directly unless the user explicitly asks and the required source repository is confirmed.
9. Keep changes scoped to the requested project. Cross-project changes require explicit justification.
10. After meaningful work, update the relevant project notes and `docs/CHANGELOG.md`.

## Before changing a project

- Identify its exact source repository and default branch in the registry.
- Inspect its README, structure, build/test commands, license, and current state.
- Check whether the project is mirrored and whether its source revision is known.
- Preserve existing conventions. Avoid unnecessary rewrites and boilerplate.
- Run relevant tests or explain why they could not run.

## Returning changes upstream

- Determine the exact source repository and base branch.
- Compare the workspace copy with the latest source revision.
- Stop if the source has changed in a way that conflicts with the agent's work.
- Propose changes through a pull request to the original repository.
- Never push directly to an original default branch.
- Report the source PR URL, changed files, tests and unresolved risks.

## Reporting

State what changed, what was tested, what remains blocked, and which original repository is affected. Do not claim that a mirror is current unless the sync system verified it.

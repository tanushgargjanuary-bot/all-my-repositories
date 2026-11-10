# All My Repositories

A central, Arena-friendly index and controlled workspace for independent GitHub projects.

**Original repositories remain authoritative.** This repository does not replace their Git history, issues, releases or settings.

## Status

- Repository inventory and operating model are being established.
- No source project code is mirrored yet.
- No source repository is approved for synchronisation.
- The hub is public. Do not import private code or private-repository metadata until it is made private.

## Start here

1. Read [AGENTS.md](AGENTS.md) before using an AI agent.
2. Review [the registry](registry/repositories.md).
3. Read [the architecture and sync model](docs/ARCHITECTURE.md).
4. Check [the roadmap](docs/ROADMAP.md) and [known limitations](docs/LIMITATIONS.md).

## Core rules

- One source repository per project.
- Explicit allowlist. Discovery never enables sync.
- Read-only import first. Export only through reviewed pull requests.
- Record source commit SHA for every mirror.
- Stop on conflicts, secret-scan findings, or unknown source state.
- Never force-push or write directly to source default branches.

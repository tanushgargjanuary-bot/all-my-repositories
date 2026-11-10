# All My Repositories

A central development workspace for exploring and maintaining multiple GitHub projects with AI agents.

**Original repositories remain the source of truth.** This repository provides a controlled workspace, project index and synchronisation layer. It does not replace the original repositories.

## Current status

- Foundation and repository inventory created.
- Source repositories are not mirrored yet.
- No source repository is enabled for synchronisation.
- This repository must be made private before private source code is imported.

See [the roadmap](docs/ROADMAP.md) for implementation stages and release gates.

## Start here

1. Read [AGENTS.md](AGENTS.md) before using an AI coding agent.
2. Review the [repository registry](registry/repositories.md).
3. Read the [architecture](docs/ARCHITECTURE.md).
4. Follow the [operating rules](docs/OPERATING_RULES.md).

## Design rules

- Original repositories remain authoritative.
- Imports are explicit and recorded by source commit SHA.
- Project directories remain isolated.
- Imports do not write to source repositories.
- Agent changes return to original repositories through pull requests.
- Secrets and local machine data are never copied.

## Layout

```
.
├── AGENTS.md
├── registry/
├── docs/
├── projects/
├── manifests/
└── .github/workflows/
```

## Why no project code yet?

The hub is currently public, while the account includes private repositories. Importing private source code into a public repository would expose it. The hub must first be made private. The initial sync pilot will then use a small, low-risk allowlist.

# Getting Started

This guide covers the current local Python application. It does not describe a hosted deployment or a system with account-wide control. The portfolio workflow explicitly scans repositories visible to a configured GitHub credential and records their metadata locally.

## Requirements

- Python 3.11 or newer.
- Git, if cloning the repository.
- A local directory for SQLite databases and backups.
- For GitHub discovery: either GitHub CLI (`gh`) authenticated with `gh auth login`, or a token in `ODP_GITHUB_TOKEN`; it must read repository metadata.
- For branch-protection inspection: the GitHub credential also needs repository `Administration: read` access. If GitHub denies it, the preflight reports `unverified` and blocks readiness rather than assuming protection.

The package has no runtime Python dependencies declared in `pyproject.toml`.

## 1. Clone and install

```bash
git clone https://github.com/tanushgargjanuary-bot/all-my-repositories.git
cd all-my-repositories
python -m venv .venv
```

Activate the virtual environment:

**Windows PowerShell**
```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows Command Prompt**
```bat
.venv\Scripts\activate.bat
```

**Linux / macOS**
```bash
source .venv/bin/activate
```

Install the package:
```bash
python -m pip install --upgrade pip
python -m pip install -e .
```

Check the CLI:
```bash
odp --help
```

## 2. Run tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

PowerShell:
```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## 3. Create a safe local workspace

Keep databases and backups outside source-control paths where practical. The example below uses `var/` and `backups/`. Check the repository's ignore rules before creating real data.

```bash
mkdir -p var backups
```

Do not commit SQLite databases, tokens, local project paths or backup snapshots.

## 4. Discover a local directory

Choose one directory deliberately. The scanner collects metadata only. It does not read file contents or execute files.

```bash
odp discover-local --root ./some-project --db ./var/provider-registry.sqlite3
```

The database must be outside the scanned root. Use depth and entry limits when needed:

```bash
odp discover-local --root ./some-project --db ./var/provider-registry.sqlite3 --max-depth 5 --max-entries 5000
```

A partial scan returns exit code 3. A failed operation returns exit code 2. A complete scan returns 0.

## 5. Connect GitHub and discover repositories

This application does not inherit credentials from ChatGPT, Arena, a browser session or another AI tool. Set up a credential for the local CLI. The simplest option is GitHub CLI:

```bash
gh auth login
gh auth status
odp github-status
```

Alternatively, set `ODP_GITHUB_TOKEN` in your shell. Do not paste tokens into chat, source files, shell history, command arguments or documentation. This CLI uses the credential to make GET requests; it does not write to GitHub.

Run an explicit discovery scan:

```bash
odp discover-github
odp repos-list
odp portfolio-summary
odp inspect-portfolio --limit 5
```

By default, discovery requests all repositories visible to that credential and saves a local inventory at `./data/portfolio.sqlite3`, with scan history at `./data/workflows.sqlite3`. Use `--allow owner/repository` to narrow the scan. `inspect-portfolio` reads selected source files at fixed commit revisions and writes redacted context packets under `./data/contexts/`; increase `--limit` (up to 100) to inspect more repositories. It does not run code or tests. Set `ODP_DATA_DIR` or pass `--db` / `--workflow-db` to choose other paths. A partial scan returns exit code 3 and is not a complete inventory. Discovery does not clone repositories, automatically watch for future repositories, or grant this project control over them.

## 6. Inspect local database health and backups

Read [CLI_REFERENCE.md](CLI_REFERENCE.md) for exact arguments. The health and backup commands require each database to be named explicitly. Restore writes to a new directory and does not overwrite live files.

## 7. Understand what you have

- The provider registry stores observations. It does not discover resources by itself.
- Discovery is metadata-only.
- Project profiles are built from existing registry rows. They do not automatically inspect source code.
- Agent and execution modules are local foundations. They are not a production agent runtime or sandbox.
- No dashboard, network API or scheduler exists.

Read [IMPLEMENTATION_AUDIT.md](IMPLEMENTATION_AUDIT.md) before assuming a capability is complete.

## 8. Where to go next

- [CLI reference](CLI_REFERENCE.md)
- [Testing and CI](TESTING_AND_CI.md)
- [Data model](DATA_MODEL.md)
- [Integration development](INTEGRATION_DEVELOPMENT.md)
- [Security threat model](THREAT_MODEL.md)
- [Next agent plan](NEXT_AGENT_PLAN.md)

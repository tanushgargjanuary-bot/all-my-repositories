# Getting Started

This guide covers the current local Python application. It does not describe a hosted deployment. The application is not yet a complete account-wide inventory product.

## Requirements

- Python 3.11 or newer.
- Git, if cloning the repository.
- A local directory for SQLite databases and backups.
- For GitHub discovery only: a GitHub token with read-only Metadata access to the repositories explicitly named in the allowlist.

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

## 5. Discover explicitly allowlisted GitHub repositories

The application does not inherit credentials from ChatGPT, a browser session or another AI tool. It needs its own runtime token.

Use a fine-grained token with read-only Metadata permission and access only to the repositories you name. Do not paste the token into chat, source files, shell history, command arguments or documentation.

**PowerShell**
```powershell
$env:ODP_GITHUB_TOKEN = "YOUR_TOKEN"
odp discover-github --allow owner/repository --db ./var/provider-registry.sqlite3
Remove-Item Env:ODP_GITHUB_TOKEN
```

**Linux / macOS**
```bash
read -s ODP_GITHUB_TOKEN
export ODP_GITHUB_TOKEN
odp discover-github --allow owner/repository --db ./var/provider-registry.sqlite3
unset ODP_GITHUB_TOKEN
```

Add one `--allow owner/repository` argument for each repository. The current client filters the paginated authenticated-user repository list through this allowlist. It is not yet an account-wide inventory workflow.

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

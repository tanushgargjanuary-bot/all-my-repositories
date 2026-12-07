# Meta-Tools Roadmap (planned, not started)

More ambitious tools to build next. Each will be production-grade with reports, backups, and dry-run support.

## 1. Dependency Checker
- Scans all Cargo.toml and pyproject.toml / requirements.txt
- Checks every dependency against a vulnerability database
- Flags outdated, unmaintained, or insecure packages
- Suggests safer alternatives and upgrade paths
- Generates a dependency health report (JSON + markdown)

## 2. Code Reviewer
- Reviews every PR/diff automatically
- Flags logic bugs, missing error handling, inconsistent style
- Checks test coverage for changed lines
- Writes review comments in GitHub-ready format
- Scores each change: safe / needs work / reject

## 3. Refactor Assistant
- Detects duplicated code, long functions, large classes
- Suggests specific refactorings: extract method, rename, split class
- Shows before/after code snippets
- Confidence-scored suggestions (only suggests high-confidence changes)
- Can apply refactors automatically with rollback

## 4. Coverage Finder
- Runs test suite and maps which functions/branches are untested
- Highlights dead code (never called)
- Recommends which tests to write first (highest risk, lowest coverage)
- Produces a coverage heatmap report

## 5. Merge Conflict Resolver
- Detects merge conflicts in PRs
- Auto-resolves trivial conflicts (import order, whitespace, non-overlapping edits)
- For complex conflicts, suggests resolutions with explanations
- Never auto-resolves logic conflicts — always flags for human review

## How they'll work
- All written in Python (like current meta-tools)
- All output JSON reports + human-readable summaries
- All support --dry-run and .bak backups
- All plug into heal_orchestrator cycles
- Run them in your Codespace alongside cargo test

## Status
Not started. Say the word and I'll build them one by one.

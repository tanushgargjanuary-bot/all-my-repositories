# Ambition: Self-Healing Developer Tooling Suite

You are reviewing a plan for an autonomous, self-healing developer tooling suite. The repository is a mixed Rust/Python monorepo. The goal is to build 11 production-grade Python tools under `src/meta_tools/` that form a closed self-healing loop: scan → detect → fix → verify → report.

These are not toy scripts. They must be reliable, safe, and ambitious — production-grade tools that a real engineering team could depend on.

## Core Principles

- **Zero network dependency.** Everything runs offline. No crates.io, PyPI, GitHub API, or external vulnerability database calls during operation.
- **Python standard library only.** No `pip install` dependencies.
- **Safety first.** Every tool supports `--dry-run` (no file changes) and creates `.bak` backups before modifying any file. Never auto-deploy, never push, never merge.
- **JSON reports + human summary.** Every tool writes a `*_report.json` and prints a short summary line.
- **Test-verified fixes.** Any tool that modifies code must re-run tests/build and roll back if tests break.
- **Pluggable into a master orchestrator.** All tools must be importable as Python modules and callable programmatically.
- **No false-positive spam.** Only flag high-confidence issues. Better to miss a bug than to cry wolf.

## The 11 Tools (build in this order)

1. **Test Evolution Engine** — Generates test stubs for untested functions; runs mutation testing (flip operators, booleans) to find weak tests; auto-strengthens weak tests with missing assertions; detects dead tests; measures assertion density and branch coverage per function. Outputs `test_evolution.json` and `TEST_GAPS.md`. Never deletes tests.

2. **Self-Healing CI Pipeline** — Parses `cargo test` and pytest JSON output; classifies failures (compilation, assertion, timeout, flaky, environment); applies targeted fixes; quarantines flaky tests in `FLAKY.md`; max 3 fix attempts then escalates to `CI_NEEDS_HUMAN.md`; auto-reverts fixes that don't make CI green. Outputs `ci_diagnosis.json` and `ci_fixes_applied.md`.

3. **Security Auto-Remediator** — Detects hardcoded secrets, SQL injection, eval/exec, shell=True, pickle, weak crypto, disabled SSL. Auto-patches: secrets→env vars, SQL→parameterized, shell=True→list args, enable SSL. Never auto-patches auth/crypto without human review. Verifies patches via test suite. Outputs `security_report.json` and `SECURITY_PATCH_LOG.md`.

4. **Performance Optimizer** — Identifies hot paths (most-called functions); detects O(n²) loops, clone-in-loop, string concat in loop, sync I/O in async; generates optimized replacements; runs micro-benchmarks before AND after; only keeps optimizations that measure as faster with statistical significance; auto-reverts failures. Outputs `perf_report.json` and `BENCHMARK_RESULTS.md`.

5. **Dependency Evolution Planner** — Scans `Cargo.toml`, `pyproject.toml`, `requirements.txt`; builds full dependency graph; checks deprecated API usage; creates upgrade order avoiding breaking changes; tests each upgrade step; detects version conflicts. Never auto-upgrades — presents a plan for approval. Outputs `dependency_plan.json` and `UPGRADE_ROADMAP.md`.

6. **API Contract Guardian** — Extracts public function signatures from Python and Rust; compares against a `contracts/` baseline; flags removed parameters, changed return types, renamed functions, added required args; detects silent breaking changes; auto-generates `MIGRATION.md` per breaking change. Version-aware per release tag. Outputs `contract_changes.json` and `MIGRATION_GUIDE.md`.

7. **Architecture Drift Detector** — Parses module imports into a dependency graph; compares against user-defined `ARCHITECTURE.md` layers (API→Service→Repository→DB); flags layer violations, circular dependencies, god modules, leaky abstractions; suggests specific code moves. Read-only — never moves code automatically. Outputs `drift_report.json` and `ARCHITECTURE_DRIFT.md`.

8. **Autonomous Bug Hunter** — Symbolically executes Python functions to find edge-case crashes; generates minimal reproduction scripts; writes the fix AND a `test_<bugname>_regression.py` test; fuzzes public APIs with random inputs; tracks bug recurrence patterns. Only applies fixes passing regression test + existing suite. Outputs `bug_hunt_report.json` and `fixes_applied.md`.

9. **Documentation Sync Engine** — Extracts docstrings; compares against actual signatures (flags mismatches); generates `docs/API_REFERENCE.md`; detects undocumented public functions; flags stale doc references; auto-updates docstrings on signature changes (parameter names only). Read-only additive. Outputs `docs_sync.json` and `API_REFERENCE.md`.

10. **Code Archaeologist** — Analyzes git history (who, when, why via commit messages); flags code unchanged 2+ years with no tests; detects dead code (imported, never called); identifies tribal knowledge (complex, uncommented, by departed authors). Read-only, high-confidence deletion suggestions only. Outputs `archaeology_report.json`, `LEGACY_RISK.md`, and `TRIBAL_KNOWLEDGE.md`.

11. **Heal Orchestrator v2** — Master controller running all tools in sequence: security → build-breaking → performance → style → docs. After each fix batch: `cargo build`, `cargo test`, mutation testing. On test breakage: roll back batch, try next option. Tracks healing velocity; escalates to `NEEDS_HUMAN_REVIEW.md` when stuck; generates `HEALING_SUMMARY.md`. Watch mode auto-heals on `git commit`. Max 5 cycles before human input. One-command total rollback.

## Repository Context

- Rust toolchain at `/usr/local/bin/cargo` and `/usr/local/bin/rustc` (v1.100.1), but crates.io is TLS-blocked here — Rust compilation/testing must happen in a Codespace with network access.
- Python 3 is available and working.
- Existing meta-tools already present (can be reused/extended): `bug_scanner.py`, `bug_fixer.py`, `heal_orchestrator.py`, `test_generator.py`, `security_scanner.py`, `perf_profiler.py`, `doc_generator.py`.

## Definition of Ambition

Each tool must:
- Be a complete, standalone Python file under `src/meta_tools/`
- Expose `scan()`, `fix()`, `verify()` functions
- Support `--dry-run` and `.bak` backups
- Write a `*_report.json` with findings summary
- Print a one-line summary to stdout
- Handle missing files, syntax errors, empty directories without crashing
- Make zero network calls

**Your task:** Review this ambition and confirm it is complete and sufficiently ambitious. If anything is missing or should be added, say so. Do not write code — this is a scope decision only. Once confirmed, the implementation will be handled separately.

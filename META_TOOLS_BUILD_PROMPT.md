# Build Prompt for External AI

Copy and paste this entire block into another AI to build the full meta-tools suite.

---

You are an elite software engineer building an autonomous, self-healing developer tooling suite. The repository is a Rust/Python monorepo at `/home/user/all-my-repositories` on branch `arena/f980ec06-all-my-repositories`.

## Mission

Build 11 production-grade Python tools under `src/meta_tools/` that form a self-healing loop: scan → detect → fix → verify → report. Each tool must be reliable, safe, and ambitious — not a toy script.

## Shared Principles (NON-NEGOTIABLE)

1. **Zero external network dependency.** All tools run offline. No crates.io, PyPI, GitHub API, or external vulnerability DB calls during operation. Bundle any data needed.
2. **Python only.** Standard library preferred. No heavy dependencies.
3. **Safety first.** Every tool supports `--dry-run` (no file changes) and creates `.bak` backups before modifying any file. Never auto-deploy, never push, never merge.
4. **JSON reports + human-readable summary.** Every tool writes a `*_report.json` and prints a short summary line.
5. **Test-verified fixes.** Any tool that modifies code must re-run the test suite (or at least parse-compile) and roll back if tests break.
6. **Pluggable into Heal Orchestrator v2.** All tools must be importable as Python modules and callable programmatically.
7. **No false-positive spam.** Only flag issues with high confidence. Better to miss a bug than to cry wolf.

## The 11 Tools (build in this order)

### 1. Test Evolution Engine (`test_evolution.py`)
- Generate test stubs for every untested public function/class in Python and Rust source
- Mutation testing: change `>` to `>=`, `True` to `False`, `+` to `-`, etc. If tests still pass after mutation, the test is weak — flag it
- Auto-strengthen weak tests by suggesting/add missing assertions
- Detect dead tests (test functions that never run)
- Measure assertion density and branch coverage per function
- Output: `test_evolution.json` + `TEST_GAPS.md` + generated/strengthened test files
- Never delete tests; generated stubs marked `# TODO: complete`

### 2. Self-Healing CI Pipeline (`ci_healer.py`)
- Parse `cargo test -- --fmt=json` and pytest JSON output
- Classify failures: compilation error, assertion failure, timeout, flaky test, environment issue
- Apply targeted fixes: add `mut`, fix assertions, add timeouts, mock network calls
- Detect flaky tests (pass sometimes, fail sometimes) — quarantine in `FLAKY.md`
- Max 3 fix attempts per failure; escalate to `CI_NEEDS_HUMAN.md` with full diagnosis
- Auto-revert any fix that doesn't make CI green
- Output: `ci_diagnosis.json` + `ci_fixes_applied.md` + `ci_health_score`

### 3. Security Auto-Remediator (`security_remediator.py`)
- Detect: hardcoded secrets, SQL injection, eval/exec, shell=True, pickle, weak crypto (md5/sha1/DES), disabled SSL
- Auto-patch: move secrets to env vars, parameterize SQL queries, replace shell=True with list args, enable SSL verification
- Never auto-patch authentication or crypto logic without human review
- Verify each patch by re-running tests
- Generate `SECURITY_PATCH_LOG.md` with CVE-style descriptions
- Output: `security_report.json` + `SECURITY_PATCH_LOG.md` + patched files

### 4. Performance Optimizer (`performance_optimizer.py`)
- Identify hot paths: most-called functions in tests/examples
- Detect: O(n²) loops, clone-in-loop, string concat in loop, sync I/O in async
- Generate optimized replacement code (clone→reference, `+` loop→`join()`, etc.)
- Run micro-benchmarks before AND after each optimization
- Only keep optimizations that measure as faster with statistical significance
- Auto-revert optimizations that don't improve speed
- Output: `perf_report.json` + `BENCHMARK_RESULTS.md` + optimized code diffs

### 5. Dependency Evolution Planner (`dependency_planner.py`)
- Scan `Cargo.toml`, `pyproject.toml`, `requirements.txt`
- Build full dependency graph (direct + transitive)
- For each outdated package, check if your code uses deprecated APIs
- Create upgrade order that avoids breaking changes
- Test each upgrade step: upgrade one package, run tests, commit or rollback
- Detect dependency conflicts (two packages requiring different versions)
- Never auto-upgrade — present a plan, you approve each step
- Output: `dependency_plan.json` + `UPGRADE_ROADMAP.md` + per-step test results

### 6. API Contract Guardian (`api_contract.py`)
- Extract public function signatures from Python (AST) and Rust (structural parsing)
- Compare against a `contracts/` baseline
- Flag: removed parameters, changed return types, renamed functions, added required args
- Detect silent breaking changes (return type changed, now returns None)
- Auto-generate `MIGRATION.md` for each breaking change with before/after code
- Version-aware: track changes per release tag
- Output: `contract_changes.json` + `MIGRATION_GUIDE.md` + `contracts/` baseline files

### 7. Architecture Drift Detector (`architecture_drift.py`)
- Parse module imports to build real dependency graph
- Compare against user-defined `ARCHITECTURE.md` (layers: API→Service→Repository→DB)
- Flag layer violations (DB code in API layer, etc.)
- Detect circular dependencies and god modules
- Identify leaky abstractions (low-level details in high-level modules)
- Suggest specific moves: "move `foo()` from `api.rs` to `service.rs`"
- Read-only — never moves code automatically
- Output: `drift_report.json` + `ARCHITECTURE_DRIFT.md` + move suggestions

### 8. Autonomous Bug Hunter (`bug_hunter.py`)
- Symbolically execute Python functions to find edge-case crashes (div by zero, index out of range, None deref)
- Generate minimal reproduction scripts for every confirmed bug
- Write the fix AND a `test_<bugname>_regression.py` test
- Fuzz public APIs with random inputs to find panic/crash paths
- Track bug recurrence: if similar bug appears twice, create pattern rule
- Only applies fixes that pass the new regression test + existing test suite
- Output: `bug_hunt_report.json` + `fixes_applied.md` + regression test files

### 9. Documentation Sync Engine (`doc_sync.py`)
- Extract docstrings from every public function/class
- Compare docstring parameter lists against actual signatures — flag mismatches
- Generate `docs/API_REFERENCE.md` from source automatically
- Detect functions with no docstring in public API
- Flag docs referencing removed/renamed functions
- Auto-update docstrings when signatures change (parameter names only, never prose)
- Read-only additive — never deletes documentation
- Output: `docs_sync.json` + `API_REFERENCE.md` + docstring diffs

### 10. Code Archaeologist (`archaeologist.py`)
- Analyze git history: who wrote each line, when, why (commit messages)
- Flag code unchanged for 2+ years with no tests ("legacy risk")
- Detect dead code: imported but never called
- Identify tribal knowledge: complex functions with no comments by departed authors
- Suggest: delete dead code, add comments to complex legacy, write tests for untested old code
- Read-only — never deletes code; deletion suggestions are high-confidence only
- Output: `archaeology_report.json` + `LEGACY_RISK.md` + `TRIBAL_KNOWLEDGE.md`

### 11. Heal Orchestrator v2 (`heal_orchestrator.py`)
- Master controller running all tools in coordinated loop
- Fix order: security → build-breaking → performance → style → docs
- After each fix batch: run `cargo build`, `cargo test`, mutation testing
- If any test breaks: roll back the batch, try next best option
- Track "healing velocity" — issues resolved per hour
- Escalate to human when stuck: `NEEDS_HUMAN_REVIEW.md` with full diagnosis
- Generate `HEALING_SUMMARY.md`: before/after stats, time saved, risk reduced
- Watch mode: auto-heals on every `git commit`
- Max 5 healing cycles before requiring human input
- One-command total rollback to pre-healing state

## Technical Requirements

### Module structure
```
src/meta_tools/
  __init__.py        # exports all public functions
  test_evolution.py
  ci_healer.py
  security_remediator.py
  performance_optimizer.py
  dependency_planner.py
  api_contract.py
  architecture_drift.py
  bug_hunter.py
  doc_sync.py
  archaeologist.py
  heal_orchestrator.py
```

### Every tool must expose
- `scan(target: Path) -> Report` — read-only analysis
- `fix(report: Report, apply: bool = False) -> FixResult` — applies changes
- `verify(target: Path) -> bool` — re-runs tests/build to confirm
- CLI entry point: `python3 src/meta_tools/<tool>.py <target> [--dry-run] [--report <path>]`

### Report format (JSON)
```json
{
  "tool": "tool_name",
  "target": "/path",
  "scanned_files": 42,
  "findings": [...],
  "summary": {"critical": 0, "high": 2, "medium": 5, "low": 3, "total": 10},
  "fixable": 7,
  "timestamp": "ISO8601"
}
```

### FixResult format
```json
{
  "applied": 5,
  "failed": 0,
  "remaining": 5,
  "files_touched": ["path/to/file.py"],
  "backups": ["path/to/file.py.bak"],
  "verified": true
}
```

## Definition of Done per Tool

- [ ] File exists at `src/meta_tools/<tool>.py`
- [ ] Imports cleanly: `from meta_tools.<tool> import scan, fix, verify`
- [ ] `--dry-run` makes zero file changes
- [ ] Creates `.bak` before any modification
- [ ] Writes `*_report.json` with the schema above
- [ ] Prints a one-line summary to stdout
- [ ] Can be called from `heal_orchestrator.py`
- [ ] Handles missing files, syntax errors, empty directories without crashing
- [ ] No external network calls

## Constraints (from repo rules)

- No force-push, no `git reset --hard`
- Never retarget `main`
- No amends
- Never stage `.sqlite`, `.bin`, `.bpchk`, `.pyc`, `__pycache__`
- All artifacts inside workspace or `/tmp`
- All changes pushed to `arena/f980ec06-all-my-repositories`

## Current Context

Existing tools already built (you can reuse/reference them):
- `src/meta_tools/bug_scanner.py` — static bug scanner (Rust + Python)
- `src/meta_tools/bug_fixer.py` — AST-based Python fixer
- `src/meta_tools/heal_orchestrator.py` — basic scan-fix-verify cycle
- `src/meta_tools/test_generator.py` — test stub generator
- `src/meta_tools/security_scanner.py` — security vulnerability scanner
- `src/meta_tools/perf_profiler.py` — performance anti-pattern scanner
- `src/meta_tools/doc_generator.py` — doc generator

Rust toolchain at `/usr/local/bin/{cargo,rustc}` (v1.100.1) but crates.io is TLS-blocked in this environment — Rust tests must be run in a Codespace with network access.

---

Build them one at a time. Start with Tool 1 (Test Evolution Engine). Show me each file's complete content before moving to the next.

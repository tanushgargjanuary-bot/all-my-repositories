# Meta-Tools Roadmap (planned, not started)

Production-grade, self-healing tools. Each one:
- Written in Python with zero external network dependency
- Outputs JSON report + human-readable summary
- Supports `--dry-run` (no file changes) and `.bak` backups
- Plugs into `heal_orchestrator` cycles
- Runs in your Codespace alongside `cargo test`

---

## 1. Dependency Checker (v1)

**What it does:** Scans every `Cargo.toml`, `pyproject.toml`, and `requirements.txt`. Checks each dependency against a local vulnerability DB. Flags outdated, unmaintained, or insecure packages.

**Advanced capabilities:**
- Builds a local vulnerability database from bundled advisories (no network needed)
- Detects transitive dependency chains and flags vulnerable indirect deps
- Suggests specific upgrade versions that fix vulnerabilities without breaking changes
- Detects unused dependencies (declared but never imported)
- Detects duplicate packages with different versions
- Generates a dependency health score per project (0-100)
- Outputs: `dependency_report.json` + `DEPENDENCY_HEALTH.md`

**Reliability:**
- Never auto-upgrades packages — only recommends
- Gracefully handles malformed manifests
- Skips non-Python/Rust files without error

---

## 2. Code Reviewer (v1)

**What it does:** Reviews every code change (diff or full file). Flags logic bugs, missing error handling, inconsistent style, and missing tests.

**Advanced capabilities:**
- Parses AST for Python and structural regex for Rust to understand code shape
- Detects functions without error returns, empty catch blocks, TODOs left in production
- Compares changed lines against project conventions (naming, line length, import order)
- Checks that every changed function has at least one test case
- Writes review comments in GitHub PR-ready format
- Scores each change: `safe` / `needs-work` / `reject`
- Detects security regressions (new `eval`, `shell=True`, hardcoded secrets)

**Reliability:**
- Only flags issues with high confidence — no false-positive spam
- Works on single files or entire PRs
- Never modifies source code during review

---

## 3. Refactor Assistant (v1)

**What it does:** Finds duplicated code, long functions, large classes, and suggests specific refactorings.

**Advanced capabilities:**
- Clone detection: finds copy-pasted code blocks across files
- Function complexity scoring (cyclomatic complexity per function)
- Suggests: extract-method, rename-variable, split-class, introduce-parameter-object
- Shows side-by-side before/after code snippets
- Confidence-scored: only auto-applies suggestions above 90% confidence
- Detects "god classes" (classes doing too many things)
- Detects feature envy (methods that use other classes more than their own)

**Reliability:**
- Auto-applies only high-confidence, behavior-preserving changes
- Creates `.bak` before every modification
- Re-runs tests after each refactor to verify nothing broke
- Rolls back automatically if tests fail

---

## 4. Coverage Finder (v1)

**What it does:** Runs your test suite and maps which functions, branches, and lines are untested.

**Advanced capabilities:**
- Instruments Python code with `trace` module; parses Rust `cargo test -- --fmt=json`
- Maps every function/method to its test coverage percentage
- Identifies dead code (never imported or called anywhere)
- Ranks untested code by risk: public API > complex logic > simple getters
- Recommends which tests to write first (highest risk, lowest effort)
- Detects tests that don't assert anything (useless tests)
- Outputs: `coverage_report.json` + `COVERAGE_HEATMAP.md`

**Reliability:**
- Non-invasive instrumentation — doesn't change source
- Works even if some tests fail (reports what passed)
- Handles async functions and generics

---

## 5. Merge Conflict Resolver (v1)

**What it does:** Detects merge conflicts in PRs and resolves the simple ones automatically.

**Advanced capabilities:**
- Parses conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`)
- Auto-resolves: import reordering, whitespace-only changes, non-overlapping edits in different regions
- For code conflicts: suggests resolution with explanation, never auto-applies
- Detects semantic conflicts (both sides changed same function differently)
- Writes resolution report: `auto-resolved` / `needs-human` / `blocked`
- Can generate a merged file preview before applying

**Reliability:**
- Never auto-resolves logic conflicts
- Creates `.bak` before any file modification
- Verifies merged file parses correctly before accepting

---

## 6. Heal Orchestrator (v2 — upgrade to existing)

**What it does:** Coordinates all tools in a self-healing loop.

**Advanced capabilities:**
- Runs all scanners (bug, security, perf) in parallel
- Applies fixes in dependency order (security fixes first, then perf, then style)
- After each fix cycle, runs `cargo build` and `cargo test`
- If any test breaks, rolls back the last batch of fixes and tries the next option
- Tracks "healing velocity" — how fast issues are being resolved
- Escalates to human when stuck: creates a `NEEDS_REVIEW.md` with all remaining issues
- Generates a final `HEALING_SUMMARY.md` with before/after stats

---

## How to build them

Each tool is a single Python file under `src/meta_tools/`:
1. `dependency_checker.py`
2. `code_reviewer.py`
3. `refactor_assistant.py`
4. `coverage_finder.py`
5. `merge_conflict_resolver.py`
6. Update `heal_orchestrator.py` to v2

**Not started yet.** Say which one to build first and I'll write it.

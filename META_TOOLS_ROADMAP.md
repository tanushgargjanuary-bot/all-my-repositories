# Meta-Tools Roadmap (planned, not started)

Autonomous, self-healing developer tools. Each one:
- Written in Python with zero external network dependency
- Outputs JSON report + human-readable summary
- Supports `--dry-run` (no file changes) and `.bak` backups
- Plugs into `heal_orchestrator` cycles
- Runs in your Codespace alongside `cargo test`
- Never auto-deploys — always leaves the final decision to you

---

## 1. Autonomous Bug Hunter

**Vision:** Doesn't just find bugs — it confirms them with proof-of-concept test cases, writes the fix, and adds a regression test so the bug can never return.

**Advanced capabilities:**
- Symbolically executes Python functions to find edge-case crashes (division by zero, index out of range, None dereference)
- Generates minimal reproduction scripts for every confirmed bug
- Writes the fix AND a `test_<bugname>_regression.py` test that would have caught it
- Fuzzes public APIs with random inputs to find panic/crash paths
- Tracks bug recurrence: if a similar bug appears twice, creates a pattern rule to catch it earlier
- Outputs: `bug_hunt_report.json` + `fixes_applied.md` + regression test files

**Reliability:**
- Only applies fixes that pass the new regression test + existing test suite
- Creates `.bak` before every change
- Rolls back automatically if any existing test breaks

---

## 2. Self-Healing CI Pipeline

**Vision:** Watches CI runs, diagnoses failures automatically, applies fixes, and re-runs CI — closing the loop end-to-end without human intervention for routine breakages.

**Advanced capabilities:**
- Parses `cargo test` / pytest JSON output to extract exact error lines and suggestions
- Classifies failures: compilation error, test assertion, timeout, flaky test, environment issue
- Applies targeted fixes based on error type (add `mut`, fix assertion, add timeout, mock network)
- Detects flaky tests (pass sometimes, fail sometimes) and quarantines them with a `FLAKY.md` report
- If a fix fails 3 times, escalates with a `CI_NEEDS_HUMAN.md` containing full diagnosis
- Auto-reverts any fix that doesn't make CI green
- Outputs: `ci_diagnosis.json` + `ci_fixes_applied.md` + `ci_health_score`

**Reliability:**
- Never merges or pushes — only suggests and applies local fixes
- Every fix verified by re-running the full test suite
- Max 3 fix attempts per failure before human escalation

---

## 3. Architecture Drift Detector

**Vision:** Compares actual code structure against your intended architecture, flags when code drifts from design, and suggests how to bring it back.

**Advanced capabilities:**
- Parses module imports to build a real dependency graph
- Compares against an `ARCHITECTURE.md` you define (layers: API -> Service -> Repository -> DB)
- Flags layer violations (e.g., DB code directly in API layer)
- Detects circular dependencies and god modules
- Identifies "leaky abstractions" (low-level details appearing in high-level modules)
- Suggests specific moves: "move `foo()` from `api.rs` to `service.rs`"
- Outputs: `drift_report.json` + `ARCHITECTURE_DRIFT.md` + move suggestions

**Reliability:**
- Read-only analysis — never moves code automatically
- Architecture rules are yours to define in `ARCHITECTURE.md`
- Works incrementally — shows drift since last scan

---

## 4. API Contract Guardian

**Vision:** Monitors every public API change, detects breaking changes before they ship, and auto-generates migration guides for consumers.

**Advanced capabilities:**
- Extracts public function signatures from Python and Rust source
- Compares current signatures against a `contracts/` baseline
- Flags: removed parameters, changed return types, renamed functions, added required args
- Detects silent breaking changes (e.g., function now returns `None` where it used to return value)
- Auto-generates `MIGRATION.md` for each breaking change with before/after code
- Version-aware: tracks changes per release tag
- Outputs: `contract_changes.json` + `MIGRATION_GUIDE.md` + `contracts/` baseline files

**Reliability:**
- Read-only — never changes your API
- Baseline stored in git, so you control what's "correct"
- Handles both Python (AST) and Rust (structural parsing)

---

## 5. Performance Optimizer

**Vision:** Not just finds slow code — benchmarks it, rewrites it to be faster, and proves the improvement with before/after numbers.

**Advanced capabilities:**
- Identifies hot paths: functions called most often in tests and examples
- Detects: O(n²) loops, clone-in-loop, string concat in loop, synchronous I/O in async
- Generates optimized replacement code (e.g., `clone()` → reference, `+` loop → `join()`)
- Runs micro-benchmarks before and after each optimization
- Only keeps optimizations that measure as faster (with statistical significance)
- Auto-reverts optimizations that don't improve speed
- Outputs: `perf_report.json` + `BENCHMARK_RESULTS.md` + optimized code diffs

**Reliability:**
- Every optimization validated by benchmark + test suite
- `.bak` before every change, auto-revert on failure
- Statistical significance required (not just one lucky run)

---

## 6. Security Auto-Remediator

**Vision:** Finds security vulnerabilities and patches them automatically with verified, safe replacements.

**Advanced capabilities:**
- Detects: hardcoded secrets, SQL injection, eval/exec, shell=True, pickle, weak crypto, disabled SSL
- Auto-patches: moves secrets to env vars, parameterizes SQL, replaces `shell=True` with list args, enables SSL verification
- Verifies each patch doesn't break functionality (re-runs tests)
- Generates `SECURITY_PATCH_LOG.md` with CVE-style descriptions
- Scans dependencies for known-vulnerable versions (local DB)
- Outputs: `security_report.json` + `SECURITY_PATCH_LOG.md` + patched files

**Reliability:**
- Never auto-patches authentication or crypto logic without human review
- Every patch verified by test suite
- `.bak` before every change, one-command rollback

---

## 7. Test Evolution Engine

**Vision:** Writes tests, mutates your code to see if tests catch the mutations, and improves tests automatically.

**Advanced capabilities:**
- Generates test stubs for every untested public function
- Mutation testing: changes `>` to `>=`, `True` to `False`, `+` to `-` — if tests still pass, the test is weak
- Auto-strengthens weak tests by adding missing assertions
- Detects dead tests (test code that never runs)
- Measures test quality: assertion density, branch coverage, edge case coverage
- Outputs: `test_evolution.json` + `TEST_GAPS.md` + generated/strengthened test files

**Reliability:**
- Never deletes tests — only adds or strengthens
- Mutation testing is read-only analysis
- Generated tests are stubs marked with `# TODO: complete`

---

## 8. Documentation Sync Engine

**Vision:** Keeps documentation in sync with code changes automatically, flags outdated docs, and writes missing docs.

**Advanced capabilities:**
- Extracts docstrings from every public function/class
- Compares docstring parameter lists against actual signatures — flags mismatches
- Generates `docs/API_REFERENCE.md` from source automatically
- Detects functions with no docstring in public API
- Flags docs that reference removed/renamed functions
- Auto-updates docstrings when signatures change (parameter names, types)
- Outputs: `docs_sync.json` + `API_REFERENCE.md` + docstring diffs

**Reliability:**
- Never deletes documentation — only adds or updates
- Docstring updates are conservative (parameter names only, never prose)

---

## 9. Dependency Evolution Planner

**Vision:** Plans and executes dependency upgrades across the whole repo with compatibility checking — not just "what's outdated" but "how to upgrade safely."

**Advanced capabilities:**
- Builds a full dependency graph (direct + transitive)
- For each outdated package, checks if your code uses any deprecated APIs
- Creates an upgrade order that avoids breaking changes
- Tests each upgrade step: upgrade one package, run tests, commit or rollback
- Detects dependency conflicts (two packages requiring different versions)
- Outputs: `dependency_plan.json` + `UPGRADE_ROADMAP.md` + per-step test results

**Reliability:**
- Never auto-upgrades — presents a plan, you approve each step
- Every upgrade step verified by test suite
- Full rollback to previous `Cargo.lock`/`requirements.txt` on failure

---

## 10. Code Archaeologist

**Vision:** Understands why code was written, flags code that's no longer needed, and preserves tribal knowledge before it's lost.

**Advanced capabilities:**
- Analyzes git history: who wrote each line, when, and why (commit messages)
- Flags code that hasn't changed in 2+ years and has no tests ("legacy risk")
- Detects code that's imported but never called (dead code)
- Identifies "tribal knowledge" — complex functions with no comments, written by people who left
- Suggests: delete dead code, add comments to complex legacy, write tests for untested old code
- Outputs: `archaeology_report.json` + `LEGACY_RISK.md` + `TRIBAL_KNOWLEDGE.md`

**Reliability:**
- Read-only — never deletes code
- Deletion suggestions are conservative (high confidence only)
- Respects `git blame` — doesn't suggest deleting recently-written code

---

## 11. Heal Orchestrator v2 (master controller)

**Vision:** Runs all tools in a coordinated self-healing loop, from scan to fix to verify to report.

**Advanced capabilities:**
- Runs all scanners (bug, security, perf, architecture, contract) in parallel
- Applies fixes in dependency order: security → build-breaking → performance → style → docs
- After each fix batch, runs `cargo build` + `cargo test` + mutation testing
- If any test breaks, rolls back the batch and tries the next best option
- Tracks "healing velocity" — issues resolved per hour
- Escalates to human when stuck: creates `NEEDS_HUMAN_REVIEW.md` with full diagnosis
- Generates final `HEALING_SUMMARY.md`: before/after stats, time saved, risk reduced
- Can run in "watch mode" — auto-heals on every `git commit`

**Reliability:**
- Max 5 healing cycles before requiring human input
- Every fix verified by full test suite
- One-command total rollback to pre-healing state

---

## Build Order (recommended)

1. **Test Evolution Engine** — gives you a safety net for all other tools
2. **Self-Healing CI Pipeline** — makes your CI reliable
3. **Security Auto-Remediator** — closes the biggest risk
4. **Performance Optimizer** — makes code faster
5. **Dependency Evolution Planner** — keeps dependencies healthy
6. **API Contract Guardian** — prevents breaking changes
7. **Architecture Drift Detector** — keeps design intact
8. **Autonomous Bug Hunter** — finds and fixes edge cases
9. **Documentation Sync Engine** — keeps docs current
10. **Code Archaeologist** — cleans up legacy risk
11. **Heal Orchestrator v2** — ties everything together

**Not started yet.** Say which one to build first and I'll write it.

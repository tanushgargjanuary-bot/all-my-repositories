# Ambition: Self-Healing Developer Tooling Suite (Scope Contract)

**Status:** Approved scope — ready for implementation.

**Verdict this replaces:** The original 11-tool inventory was a feature list without shared substrate. This document adds the shared core, transaction engine, findings store, eval harness, policy layer, and explicit tiers so the 11 tools behave as one production system rather than 11 divergent scripts.

## Core Principles (non-negotiable)

1. **Zero network dependency.** Everything runs offline. No crates.io, PyPI, GitHub API, or external vulnerability DB calls during operation.
2. **Python standard library only.** No `pip install` dependencies.
3. **Safety first.** Every tool supports `--dry-run` (no file changes) and creates backups via the transaction engine (not `*.bak` next to source). Never auto-deploy, never push, never merge.
4. **JSON reports + human summary.** Every tool writes a `*_report.json` with the shared schema and prints a one-line summary.
5. **Test-verified fixes.** Any tool that modifies code must re-run tests/build and roll back if tests break.
6. **Pluggable into a master orchestrator.** All tools importable as modules, callable programmatically.
7. **No false-positive spam.** Confidence score per finding, stable fingerprints for dedupe, suppression file with expiry, low-confidence bucket excluded from headline count, ratchet/"no new debt" mode, max-findings cap.

## Shared Substrate (required before any tool builds on it)

### 1. Core package (`src/meta_tools/_core/`)
- `report.py` — shared JSON schema: `schema_version`, `run_id`, `tool`, `repo_rev`, `findings[]`, `applied[]`, `skipped[]`
- `finding.py` — `Finding` dataclass: file, line, pattern, severity, message, suggestion, fixable, confidence (0.0–1.0), fingerprint
- `transaction.py` — change-set transactions: `reports/<run_id>/` manifest (path, pre-hash, post-hash, pre-image, tool, confidence, reason); atomic apply; `meta_tools rollback <run_id>` and `rollback --last`
- `fs_utils.py` — atomic file writes, file locking, hash computation, redaction
- `config.py` — `.meta_tools/config.toml` for timeouts, report locations, Python floor
- `lock.py` — inter-process file locking (watch mode + IDE + parallel tools won't corrupt each other)

### 2. Findings store (`.meta_tools/findings/`)
- Stable fingerprints for dedupe across runs
- Suppression file (`.meta_tools/ignore.toml` with justification + expiry so suppressions rot visibly)
- Low-confidence bucket excluded from headline count
- Ratchet / "no new debt" mode: pre-existing issues don't re-alarm
- Max-findings cap per run
- Persisted run history — enables "healing velocity" and flaky detection

### 3. Policy/permissions layer (`.meta_tools/policy.toml`)
- Which paths, severities, and change classes are auto-patchable
- Append-only audit log
- "Enforceable and auditable" — safety is enforced, not an adjective

### 4. Self-test / eval harness (`src/meta_tools/tests/`)
- Per-tool test suites + fixtures
- **Eval corpus:** seeded repo with N planted bugs per class and N known-clean files
- Measure precision/recall to defend "no false positives" with numbers
- Determinism: same input → same report (modulo timestamps + stable ordering)

## The 11 Tools (tiered ambition — not equal depth)

### Tier 1 (production-grade, tested, eval-backed) — build first
**#3 Security Auto-Remediator** — detect hardcoded secrets, SQL injection, eval/exec, shell=True, pickle, weak crypto, disabled SSL. Auto-patch: secrets→env vars, SQL→parameterized (literal strings only), shell=True→list args, enable SSL. Never auto-patch auth/crypto/networking without human review (`review_required`). Redact secret values in reports/manifests/backups. Output `security_report.json` + `SECURITY_PATCH_LOG.md`.

**#5 Dependency Evolution Planner** — scan `Cargo.toml`/`pyproject.toml`/`requirements.txt`; build dependency graph; check deprecated API usage; create upgrade order avoiding breaking changes; test each upgrade step; detect version conflicts. Never auto-upgrade — present plan for approval via proposal directory → human review → `apply` subcommand. Output `dependency_plan.json` + `UPGRADE_ROADMAP.md`.

**#11 Heal Orchestrator v2** — master controller; fix order: security → build-breaking → performance → docs (no style tool exists). After each fix batch: `cargo build`, `cargo test`. On test breakage: roll back batch, try next option. Strictly serialized change-sets, re-scan between applies, persisted cycle/attempt counters (max 3 attempts per failure, max 5 cycles per run), never heal uncommitted work. Output `HEALING_SUMMARY.md`.

### Tier 2 (build next)
**#1 Test Evolution Engine** — generate test stubs for untested functions; mutation testing with mutant budget and time cap; auto-strengthen weak tests; detect dead tests. Output `test_evolution.json` + `TEST_GAPS.md`.

**#2 Self-Healing CI Pipeline** — parse `cargo test -- --fmt=json` and pytest JSON; classify failures; apply targeted fixes; quarantine flaky tests in `FLAKY.md` (requires persisted run history from findings store); max 3 attempts; escalate to `CI_NEEDS_HUMAN.md`. Output `ci_diagnosis.json`.

**#6 API Contract Guardian** — extract public signatures from Python (AST) and Rust (structural); compare against `contracts/` baseline; flag removed params, changed return types, renamed functions; generate `MIGRATION.md`. Version-aware via `snapshot` command + baseline storage format. Output `contract_changes.json`.

**#7 Architecture Drift Detector** — parse imports into dependency graph; compare against `ARCHITECTURE.md` layers; flag layer violations, circular deps, god modules; suggest code moves. Read-only. Output `drift_report.json`.

### Tier 3 (thin, read-only, cheap — build last)
**#4 Performance Optimizer** — identify hot paths via `sys.setprofile`/`cProfile` when bench harness exists, static heuristics otherwise; detect O(n²) loops, clone-in-loop; micro-benchmarks with warmup, n≥30, ≥5% effect, p<0.05; else discard. Output `perf_report.json`.

**#8 Autonomous Bug Hunter** — property/boundary fuzzing (NOT symbolic execution — no SMT solver offline); generate minimal reproduction scripts; write fix + `test_<bugname>_regression.py`; fuzz public APIs with bounded concrete fuzzing. Output `bug_hunt_report.json`.

**#9 Documentation Sync Engine** — extract docstrings; compare against signatures; generate `docs/API_REFERENCE.md`; flag undocumented public functions; auto-update docstrings on signature changes (parameter names only). Output `docs_sync.json`.

**#10 Code Archaeologist** — analyze git history (who, when, why via commit messages); flag code unchanged 2+ years with no tests; detect dead code; identify tribal knowledge. Needs `team.json` roster for "departed authors" — else degrades to "no commits in N days." Read-only. Output `archaeology_report.json`.

## Verification Policy (Rust cannot compile here)

- **Tools must never apply unattended changes to `.rs` files in this environment.** Emit a **proposal queue** (`.meta_tools/queue/*.patch`) for the Codespace to consume; mark those findings `verification: deferred`.
- **Capture pre-change state** and refuse to heal a red tree (or explicitly quarantine it), otherwise breakage can't be attributed.
- **Per-tool targeted test invocation**, hard wall-clock caps, invariant: *unverified change is never applied.*
- Running the repo's test suite executes untrusted code — bounded by timeout, no network, resource limits.

## Non-Functional Spec

- Python floor: **3.11+** (needed for `tomllib` — the only stdlib TOML parser for `Cargo.toml`/`pyproject.toml`)
- Per-tool timeouts, repo-size limits, symlink/binary/non-UTF-8/CRLF handling
- Report location + gitignore (`.meta_tools/` gitignored; backups never `*.bak` next to source)
- One-line summary format: `<tool> <target> | <n> findings | <n> applied | <n> reverted | exit <code>`
- Exit codes: 0 clean / 1 findings / 2 error / 3 needs-human

## Out of Scope

- No network, no containers/infra, no database, no dependency vulnerability data (#5 is version planning only), no Rust compilation in this environment, no git-history secret scanning.

## Build Order

1. Core package + findings store + transaction engine + policy layer + eval harness
2. Tool #3 Security Auto-Remediator through orchestrator #11 (one vertical slice end-to-end)
3. Remaining Tier 1 tools
4. Tier 2 tools
5. Tier 3 tools

**Your task:** Confirm this scope contract is complete and buildable. Do not write code — this is a scope decision only. If anything is missing or should change, say so before implementation begins.

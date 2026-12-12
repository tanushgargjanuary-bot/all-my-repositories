# Meta-Tools Roadmap (scope-contract version)

**Source of truth:** `META_TOOLS_BUILD_PROMPT.md` — read that first. This page is the build-order summary.

## Shared Substrate (build first — before any tool)

| Component | Purpose |
|-----------|---------|
| `_core/` package | shared report schema, finding model, fs utils, config, file locking |
| Findings store | `.meta_tools/findings/` — fingerprints, suppression w/ expiry, ratchet mode, run history |
| Transaction engine | `.meta_tools/queue/` — change-set manifests, atomic apply, `rollback <run_id>` / `rollback --last` |
| Policy layer | `.meta_tools/policy.toml` — which paths/severities are auto-patchable; append-only audit log |
| Eval harness | `tests/` per tool + seeded corpus with planted bugs; precision/recall measurement |

## Tool Tiers (build in order)

### Tier 1 — production-grade, eval-backed
1. **Security Auto-Remediator** — detect + patch secrets, SQLi, shell=True, weak crypto, disabled SSL; never auto-patch auth/crypto; redact secrets in reports
2. **Dependency Evolution Planner** — scan manifests, plan upgrades, test each step, never auto-apply
3. **Heal Orchestrator v2** — master controller; serialized change-sets; re-scan between applies; rollback on test breakage

### Tier 2
4. **Test Evolution Engine** — test stubs, mutation testing (capped), dead-test detection
5. **Self-Healing CI Pipeline** — parse test JSON, classify failures, targeted fixes, flaky quarantine
6. **API Contract Guardian** — signature comparison vs baseline, migration guides
7. **Architecture Drift Detector** — import graph vs `ARCHITECTURE.md`, layer violation flags

### Tier 3 — thin, read-only
8. **Performance Optimizer** — cProfile hot paths, micro-benchmarks with statistical thresholds
9. **Documentation Sync Engine** — docstring/signature diff, API reference generation
10. **Code Archaeologist** — git history analysis, legacy risk, tribal knowledge

## Verification Policy

- `.rs` files: never auto-patched here — emit proposal queue `.meta_tools/queue/*.patch` for Codespace
- Never heal a red tree; capture pre-change state
- Unverified change is never applied; per-tool timeouts; test suite = untrusted code (bounded)

## Out of Scope

- No network, no containers, no DB, no CVE/vuln data, no Rust compilation here, no git-history secret scanning.

## Build Sequence

1. Substrate (core + findings + transaction + policy + eval)
2. Tier 1 vertical slice (Security → Orchestrator end-to-end)
3. Remaining Tier 1 → Tier 2 → Tier 3

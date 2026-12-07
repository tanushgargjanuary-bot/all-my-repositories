# Ultron Full Audit — Part Inventory

## Tier 1: Compiled Rust Core (must pass `cargo test --workspace`)

### ultron-core (18 files)
1. src/lib.rs — crate root, module declarations
2. src/nonce.rs — session nonce store (gate 5)
3. src/provenance.rs — Cedar policy gate (gate 4)
4. src/policy.rs — Cedar engine wrapper
5. src/signing.rs — Ed25519 sign/verify
6. src/effect.rs — pre/post hash checks (gate 6)
7. src/dag.rs — spine runner
8. src/fencing.rs — lease manager
9. src/a11y/mod.rs — accessibility module root
10. src/a11y/tree.rs — a11y tree
11. src/gamescope/mod.rs — gamescope module root
12. src/gamescope/pointer.rs — pointer handling
13. src/gamescope/registry.rs — app registry
14. src/epistemic/mod.rs — epistemic module root
15. src/epistemic/bald.rs — BELIEF model
16. src/epistemic/beta.rs — beta distribution
17. src/epistemic/decay.rs — confidence decay
18. src/epistemic/spawner.rs — investigation spawner
19. src/bin/ultron-spine.rs — spine binary

### ultron-core tests (6 files)
20. tests/provenance.rs — gate 4 tests
21. tests/nonce.rs — gate 5 tests
22. tests/effect.rs — gate 6 tests
23. tests/cedar_allow_deny.rs — Cedar policy tests
24. tests/ed25519.rs — signing tests
25. tests/spine_integration.rs — spine integration

### ultron-ipc (6 files)
26. src/lib.rs — IPC crate root
27. src/frame.rs — frame encoding
28. src/ring.rs — ring buffer
29. src/notify/mod.rs — notify module
30. src/notify/connect.rs — connection handling
31. examples/roundtrip.rs — roundtrip example

### ultron-ipc tests (2 files)
32. tests/connect_policy.rs — connection policy tests
33. tests/ring_roundtrip.rs — ring roundtrip tests

### ultron-memory (5 files)
34. src/lib.rs — memory crate root
35. src/causal.rs — causal ordering
36. src/crypto_shred.rs — crypto shredding
37. src/queue.rs — queue
38. src/schema.rs — schema

### ultron-memory tests (1 file)
39. tests/migration.rs — migration tests

### ultron-proto (3 files)
40. src/lib.rs — proto crate root
41. build.rs — build script
42. tests/canonical_parity.rs — canonical parity tests
43. tests/roundtrip.rs — proto roundtrip

### ultron-supervisor (8 files)
44. src/lib.rs — supervisor crate root
45. src/heartbeat.rs — heartbeat monitoring
46. src/oom.rs — OOM killer
47. src/policy.rs — supervisor policy
48. src/reaper.rs — child reaper
49. src/sandbox/mod.rs — sandbox module
50. src/sandbox/landlock.rs — landlock sandbox
51. src/spawn.rs — process spawning
52. src/subreaper.rs — subreaper

### ultron-supervisor tests (6 files)
53. tests/handoff.rs — handoff tests
54. tests/heartbeat.rs — heartbeat tests
55. tests/landlock.rs — landlock tests
56. tests/reaper_oom.rs — reaper OOM tests
57. tests/restart.rs — restart tests

### ultron-cdp (2 files)
58. src/lib.rs — CDP worker
59. Cargo.toml — CDP dependencies

### Config (3 files)
60. Cargo.toml — workspace root
61. Cargo.lock — dependency lockfile
62. .cargo/config.toml — cargo config

## Tier 2: Meta-Tools (src/meta_tools/)
63. __init__.py — exports
64. _core/__init__.py — core exports
65. _core/report.py — report schema
66. _core/finding.py — finding model
67. _core/transaction.py — transaction engine
68. _core/fs_utils.py — filesystem utilities
69. _core/config.py — configuration
70. _core/lock.py — file locking
71. policy.py — permissions + audit log
72. bug_scanner.py — static bug scanner
73. bug_fixer.py — automated fixer
74. heal_orchestrator.py — scan→fix→verify cycle
75. test_generator.py — test stub generator
76. security_scanner.py — security scanner
77. perf_profiler.py — performance profiler
78. doc_generator.py — doc generator
79. security_remediator.py — security auto-remediator
80. dependency_planner.py — dependency upgrade planner
81. ci_healer.py — CI healer
82. api_contract.py — API contract guardian
83. architecture_drift.py — architecture drift detector
84. test_evolution.py — test evolution engine
85. bug_hunter.py — autonomous bug hunter
86. doc_sync.py — documentation sync
87. archaeologist.py — code archaeologist
88. performance_optimizer.py — performance optimizer
89. cargo_check.py — compiler error checker

## Tier 3: Python Tools (tools/, src/odp_core/, python/ultron_workers/)
90-140: ~50 Python tool files

## Tier 4: Prototypes (docs/prototypes/)
141-190: ~50 prototype files

## Tier 5: Formal Model (lean/)
191: CedarModel.lean

## Tier 6: Registry payloads (registry/)
192-200: ~10 payload files

## Total: ~200 parts to audit

**Status: Starting audit of Tier 1 (compiled Rust core) — these must pass `cargo test --workspace`**

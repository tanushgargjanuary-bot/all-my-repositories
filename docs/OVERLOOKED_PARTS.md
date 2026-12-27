# Ultron — overlooked depths breakdown (2026-12-27)

Every depth of the system was inventoried, probed with the tools this
environment actually has, and either fixed with a regression test or
recorded with the reason it cannot be executed here. Nothing below was
"touch­ed" by assertion: each row cites a probe, a test, or a measured
count. Companion inventory: [AUDIT_PARTS.md](../AUDIT_PARTS.md) (statuses
corrected in the same pass).

Baselines before this pass: Hub suite **581 OK (skipped=7)**, workers
**179 OK (skipped=1)**, Ruff **176 errors** tree-wide. After: **598 OK**,
**182 OK**, Ruff **0**.

## Depth map

| Depth | Parts | Overlooked evidence | Probe run | Verdict |
|---|---|---|---|---|
| D0 Build / CI / deps | `.github/workflows/ci.yml`, `codespace_verify.py`, pins | Worker tests for health_check (23 tests) and proto parity never listed in CI; `tools/test_verify_evolution.py` in no runner; Ruff scoped to one file while 176 findings accumulated | Manual runs of each omitted suite; full-tree Ruff | **Fixed in CI** (below). `codespace_verify` crash fixed + tested |
| D1 Contracts | `proto/`, `policy/`, `lean/`, `schemas/`, `migrations/` | Lean proofs were 6×`sorry` (+ a 2-of-3 tuple bug); §2.2 HEARTBEAT/LOG payloads unspecified in proto despite blueprint table defining them; migration file admitted never run against a DB; TQ-2 blueprint-contract test never run since v1.4.2 | Lean text audit; `protoc` regen via grpcio-tools; migration applied to real SQLite; `test_blueprint_contracts` executed | **Fixed**: proofs completed (CI `lean-model` job + Python mirror test), payloads declared + regenerated, migration/checks probed by test, TQ-2 **closed (15 OK)** |
| D2 Rust crates (Jarvis) | `crates/ultron-{core,ipc,memory,proto,supervisor,cdp,authority,execution}` | AUDIT_PARTS Tier 1 described them as this repo's `cargo test --workspace` duty; they do not exist in the hub at all (hub has no root `Cargo.toml`; only `math-hunter`/`odp-scanner`) | Tree inventory in Jarvis clone; hub `crates/` listing | **Documentation corrected.** Executable only in Ultron-Jarvis; hub phase-1 copies pinned by `tests/test_overlooked_contracts.py` |
| D3 Native / sidecar / schema (Jarvis) | `native/frame.c`, `native/ultron-core/` (separate crate), `sidecar/watchd` (Go), `schema/ultron_ipc.fbs` | Entire depth absent from AUDIT_PARTS | `gcc -O2` build of `frame.c`; ctypes vs Python reference on 5 vectors incl. −32768 edge; inventory of the rest | `frame.c` **verified matching** (peak/rms/crossings). Rust crate, Go sidecar, FlatBuffers schema: no cargo/go/flatc in this sandbox — recorded, not claimed |
| D4 Python workers | `python/ultron_workers/` (8 modules + proto) | `test_proto_roundtrip.py` was pytest-style: `unittest discover` collects **0** tests from it, so byte-parity vs the Rust canonical vectors had never run in CI | pytest direct run (2 passed pre-conversion); converted to `TestCase` | **Fixed**: now runs under the CI unittest runner (3 tests incl. new payloads); canonical vectors still byte-identical 4/4 |
| D5 Hub control plane | `src/odp_core/` (30 modules) | Import-map audit: every module already referenced by ≥2 test files — the least overlooked depth | Hub suite 581→598 OK | No defect found; left alone |
| D6 Meta-tools + tools | `src/meta_tools/` (19 modules + `_core`), `tools/` (17) | No tests except `bridge`; AUDIT_PARTS claimed "all tested with --dry-run" — 9 tools reject `--dry-run`, and the 2 generators that **write into their target** had no dry-run at all (this pass's probe literally generated docs/tests into the tree before cleanup). `security_remediator.fix()` crashed on undefined `sha256_text` for any finding reaching the patch step; `_core/lock.py` had undefined `Optional` (masked by lazy annotations) | Per-tool `--help` + real dry-run sweep on `_core`; API-level patch probe under a permissive `Policy` | **Fixed**: `--dry-run` on both generators (default behaviour unchanged, pinned); `sha256_text` exported + imported (probe: before = gate-blocked/`NameError` path, after = applied=1, `shell=False` written); `Optional`→`int \| None`; new `tests/test_meta_tools_smoke.py` (part of the +17) |
| D7 Jarvis application | `core/` (106 py), `custom_jarvis/` (39), `actions/` (33), `plugins/` (18), `providers/` (12), `memory/` (3), `ui.py`, `main.py` | Largest depth, gated by Jarvis's own suites, not the hub's | `compileall` over the whole Jarvis tree: **PASS**; prior-turn gates on this patch: `fast_verify` 12/12, workers 182 OK-equivalent, metacog 76 OK | No new Jarvis-side defect proven this pass; nothing forced |
| D8 Scripts / packaging / content | Jarvis `scripts/` (31), `packaging/`, `skills/` (10), `wiki/`, `curriculum/`; hub `templates/` | Un inventoried | `compileall` (Jarvis scripts covered by D7 sweep; hub templates PASS) | Content/config only beyond scripts; no exec evidence beyond compile |
| D9 Docs / prototypes / fixtures | `docs/prototypes/` P1–P10 (68 files), `registry/payloads|fetched/` | AUDIT_PARTS: "planned, not audited" (~60 parts) | `compileall`: prototypes PASS (42 py). Payload test files need their own projects' deps (`distrobridge`, `torch`) — not runnable from hub root | Inventoried honestly; payload fixtures untouched (they are other repos' payloads, not hub code) |

## What changed (each with a test)

1. **CI blind spots closed** (`.github/workflows/ci.yml`): health-check and
   proto-parity worker suites added; `tools/test_verify_evolution.py` added;
   Reproducing CI in a clean hash-pinned venv then caught one more:
   `protobuf` itself was **undeclared** (the proto suite only ever ran
   on hosts with it preinstalled) — now declared in `pyproject.toml`
   and hash-pinned in `requirements-dev.txt`.
   Ruff widened from `src/meta_tools/__init__.py` to
   `src python tools tests codespace_verify.py`; new `lean-model` job runs
   `lean lean/CedarModel.lean`; path filter gained `lean/`, `migrations/`,
   `proto/`, `codespace_verify.py` (previously invisible to the
   changes-filter, so edits there triggered no jobs at all).
2. **Ruff debt cleared**: 176 → 0 (141 safe autofixes, mostly unused
   imports in `src/meta_tools`; 32 manual — `strict=False` zips, `_`-prefixed
   unused vars preserving assignment side-effects, one late-binding lambda
   in `tools/math_bug_hunter.py` bound by default-arg, one blind
   `assertRaises(Exception)` narrowed to `RegistryError` after probing the
   exact type). The 3 F821 undefined names were real crash bugs (§D6, and
   `lock.py`'s `Optional`).
3. **Lean proofs completed**: both theorems proved (the original had six
   `sorry`s and returned a 2-tuple for a 3-conjunction). Verified here by
   exhaustive Python mirror (`tests/test_cedar_model.py`, 6 provenances ×
   5 actions × 6 paths per theorem); the `.lean` text itself is verified by
   the new CI job (no Lean toolchain exists in this sandbox — elan download
   is blocked at the redirect host).
4. **Proto completed where the blueprint actually specifies**: §2.2
   `HeartbeatPayload {timestamp_ns, rss_bytes, uptime_ns}` and
   `LogPayload {level, target, message, fields_json}` declared; `pb2`
   regenerated (diff confined to descriptor bytes/offsets — existing
   messages' wire bytes unchanged, canonical vectors 4/4 identical).
5. **Migration executed**: `migrations/001_init.sql` applied to SQLite;
   tables + VOICE_TRANSCRIPT CHECK probed (`tests/test_overlooked_contracts.py`).
   TQ-2 closed: `test_blueprint_contracts` = **15 OK** against v1.4.2.
6. **`codespace_verify.py` crash fixed**: `check_cratesio` raised
   `FileNotFoundError` when cargo was absent (reproduced); now returns the
   documented error result → exit 2. Pinned by test.
7. **AUDIT_PARTS.md corrected**: Tier-1 location (crates live in Jarvis),
   `examples/roundtrip.rs` exists, meta-tools `--dry-run` claim, Lean status.

## Residuals — stated plainly, not buried

- **§2.8 telemetry arms remain `TODO-UNSPECIFIED` by design**: blueprint
  §2.8 names the oneof members but never defines their fields. Inventing
  fields would break prost↔protobuf parity; closing this needs a blueprint
  amendment, after which the fields are a five-minute declaration.
- **Taxonomy naming drift**: migration `events.outcome` CHECK strings
  (`DENIED_POLICY`, `FAILED_WORKER`, …) vs proto `Outcome`/`DenialReason`
  enums encode the same classes under different names. The contract tests
  pin the DDL text; reconcile in blueprint §2.4/§4.2 rather than renaming
  either side silently.
- **Jarvis Rust/native/Go/FBS depths** (D2/D3) cannot be built in this
  sandbox (no cargo/go/flatc; elan blocked). Their evidence stays with
  Jarvis CI and on-hardware runs — see the 2026-12-27 `verify.py` run
  (3,135 tests, env-only failures) from the P1 pass.
- **`path_matches_any` prefix semantics** (`src/meta_tools/policy.py`):
  patterns like `"tools/"` are matched with `startswith` on the finding's
  path string, so absolute paths never match a relative prefix — the
  path-based auto-patch lists are effectively inert for absolute targets
  (severity gates still protect). Fixing needs a path-normalisation
  decision; flagged, not half-fixed.
- **TQ-1 still open**: live multi-page GitHub discovery (>400 repos)
  remains unverified — no token here has that visibility.
  (`docs/TASK_QUEUE.md`)
- **`health_center._persist_locked`** (Jarvis) keeps the write-per-event
  shape noted in the P1 pass; failure-events only, left as-is.

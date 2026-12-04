# Agent Handoff — Create: Bureaucracy

**Last handoff update:** 2026-12-04  
**Default branch:** `main`  
**Project target:** Minecraft 1.20.1 / Forge 47.3.0  
**State:** paused by project owner; repository prepared for a new agent. This is a handoff snapshot, not a claim of runtime or release completion.

## Start here

Read these files in this order:

1. `README.md` — human-facing project overview and supported workflows.
2. `_RULES.md` — normative gameplay, safety, performance and architecture constraints.
3. `00_syntax_reference.js` (under the KubeJS scripts) — immutable API/syntax reference; do not invent APIs.
4. `MASTER_SPEC_V1.md` — implementation specification, subordinate to `_RULES.md`.
5. `COHESION_MATRIX.md` — current cross-system ownership and status.
6. `WIP.md` — implementation backlog and runtime acceptance checklist.
7. `RUNTIME_EVIDENCE_PIPELINE.md` — installed mod inventory capture, schema and limitations.
8. `COHESION_PROCESS_PROMPT.md` — required repository-wide audit/correction method.
9. `COHESION_AUDIT_REPORT.md` — latest audit findings.
10. `_AI_SYNC.md` — chronological history only; older entries are not current status.

If two files disagree, follow the source-of-truth hierarchy in `COHESION_PROCESS_PROMPT.md`. Do not treat a checked WIP item, generated artifact, passing static CI, or README feature description as proof of in-game behavior.

## Current repository snapshot

- Main contains the bounded recursive Forge Jar-in-Jar inventory implementation merged from PR #4.
- PR #4: https://github.com/tanushgargjanuary-bot/Create-Bureaucracy-Minecraft-Modpack-/pull/4
- Merge commit: `fe20210a251cd0cdfbe2518c3ae48a0af25fef96`.
- PR #4 head: `b695e2ce8ff7c238ee5922e5c86b4ef7744caead`.
- All eight reported checks on that PR head completed successfully: Full Static Audit, Windows Tooling Tests, CodeQL aggregate, CodeQL Rust, Python, Actions, JavaScript/TypeScript, and Semgrep.
- Windows tooling workflow included 47 Python tests for the runtime inventory collector.
- These checks validate source/tooling only. They do not validate a live Minecraft instance.
- Documentation/status commits were applied after the PR merge. No push workflow run was associated with the latest documentation-only commit when checked; rerun the repository audit/CI before the next code change or release decision.
- WIP checklist count at this handoff: **275 checked / 80 unchecked / 355 total (77.5%)**. This is checklist completion, not project completion or runtime acceptance.

## What the runtime inventory now does

`tools/runtime_inventory.py`:
- Captures the Forge/Minecraft startup fingerprint and hashes direct/top-level mod JARs.
- Parses top-level `mods.toml` metadata and declared dependencies.
- Recursively inspects explicitly declared Jar-in-Jar archives in memory, with bounded archive, entry, depth, count, metadata and cumulative decompression limits.
- Records embedded archive provenance, coordinates, versions, SHA-256 hashes and embedded mod metadata candidates.
- Uses schema version 2: `inventory.mods` is top-level only; `inventory.embedded_mod_candidates` is separate.
- Does not extract nested archives to disk.
- Does not treat an embedded candidate as a loaded mod or as satisfying a mandatory dependency.
- Does not emulate Forge's Maven version resolver or claim version compatibility.

Run after launching the actual target instance at least once:

```powershell
python tools/runtime_inventory.py --instance-dir "D:\Games\CurseForge\Instances\Create Bureaucracy" --side client --output runtime-evidence.json
```

For a dedicated server use `--side server`. Keep the resulting inventory local unless the owner explicitly wants to publish the installed mod list.

## Highest-priority remaining work

### 1. Close runtime evidence with real Forge data
- Obtain an actual Minecraft 1.20.1 / Forge 47.3.0 client and dedicated-server instance with the intended installed mods.
- Run the collector on both sides; preserve reports and startup logs as private acceptance evidence.
- Determine a defensible way to capture Forge's actual Jar-in-Jar selected archive identities and versions. Do not infer selection from candidate metadata or filenames.
- Determine how actual mod dependency range acceptance can be evidenced by Forge itself. Do not write a partial Maven parser and label it Forge-compatible.
- Update the schema/docs/tests only after the capture mechanism is grounded in actual Forge behavior.

### 2. Perform real gameplay acceptance
- Clean Forge/KubeJS startup and recipe reload; inspect logs and verify all 65 manifest recipes and their outputs/catalysts/sequenced assembly.
- Verify custom item registration, textures and localization.
- Verify FTB Quests Edit Mode, progression, repeatable tasks, rewards, commands and saved-world migration on a disposable duplicate world.
- Verify Villager Workers native food-strike/recovery behavior; do not script it.
- Verify FTB Chunks first-login claim behavior and the actual claimed footprint.
- Print and commission each structural NBT template with the Schematicannon; configure/test filters, 95% stop / 75% resume, Display Link/Board, clutch wiring and machine physics.
- Exercise train schedules, chunk wake/sleep, multi-train interactions and Chapters 7–9 systems.
- Profile representative workloads with Spark on documented hardware; do not claim performance targets from design specs alone.

### 3. Close release readiness
- Supply and record a real, non-empty installed mod inventory.
- Resolve verified CurseForge projectID/fileID pairs; do not fabricate IDs from Modrinth hashes.
- Run the release packager and import-test CurseForge, Modrinth and generic exports in their target launchers.
- Test Windows sync/rollback on a real disposable launcher instance, including backup restore and running-process warnings.
- Re-run all CI after any changes and refresh this handoff/status documentation.

### 4. Final cohesion audit
- Follow `COHESION_PROCESS_PROMPT.md` end-to-end.
- Trace each feature through spec → canonical source → implementation → generated outputs → localization/UI → quests → tests → docs → release.
- Update `COHESION_MATRIX.md`, `WIP.md`, `README.md`, `COHESION_AUDIT_REPORT.md` and this handoff together.
- Keep implementation status separate from runtime acceptance.

## Important known limitations — do not silently erase

- No actual installed mod JAR inventory has been supplied to this repository.
- No real Forge gameplay acceptance has been performed.
- 65 custom manifest recipes are source/static audited, not proven to reload in the target instance.
- 227 canonical quests are compiled/static audited, not proven in FTB Quests Edit Mode or a live save.
- Nine generated NBT assets are structural layout templates, not functioning Create contraptions.
- Smart Halt block-entity filters, thresholds, redstone wiring and Display Link/Board pairing require in-game commissioning.
- Chapter 6 cake production and full digital-storage integration remain incomplete.
- Chapter 7–9 train, chunk sleep/wake, freight and monument systems need runtime acceptance.
- Release staging requires a real non-empty mods directory; CurseForge IDs are not yet verified.
- Host performance benchmarks and real Windows launcher end-user acceptance remain open.
- The runtime collector's Forge Jar-in-Jar selection and dependency version-range semantics remain `not_evaluated`.

## Local validation commands

Run from the repository root with the documented toolchains:

```powershell
# Runtime inventory Python suite
python -m py_compile tools/runtime_inventory.py tools/test_runtime_inventory.py
python -m unittest discover -s tools -p "test_*.py" -v

# Rust formatting
cargo fmt --manifest-path tools/meta_chain/Cargo.toml -- --check
cargo fmt --manifest-path tools/validator/Cargo.toml -- --check
cargo fmt --manifest-path tools/native_kernel/Cargo.toml -- --check

# Rust tests
cargo test --manifest-path tools/meta_chain/Cargo.toml --all-targets
cargo test --manifest-path tools/validator/Cargo.toml --all-targets
cargo test --manifest-path tools/native_kernel/Cargo.toml --all-targets

# Rust Clippy
cargo clippy --manifest-path tools/meta_chain/Cargo.toml --all-targets -- -D warnings
cargo clippy --manifest-path tools/validator/Cargo.toml --all-targets -- -D warnings
cargo clippy --manifest-path tools/native_kernel/Cargo.toml --all-targets -- -D warnings

# Full repository audit (PowerShell / Windows environment)
./tools/audit_all.ps1
```

The exact CI workflows are under `.github/workflows/`. Read the workflow files before assuming a local command is equivalent to CI. Static tests use synthetic fixtures and do not require or prove a running game.

## Engineering constraints

- No MineColonies; Villager Workers only. Do not implement extra pathfinding NPCs.
- Do not script Villager Workers' native food-strike AI.
- No gameplay per-tick polling; do not add tick event handlers.
- No global item-despawn sweeper.
- Keep custom Create processing recipe ownership in the canonical manifest loader.
- Keep `config/bureaucracy/Quests.md` canonical for quests and regenerate generated outputs with Meta-Chain.
- Do not hand-edit generated SNBT or localization outputs unless the generator's ownership rules explicitly permit it.
- Keep generated structural schematics described as templates until physically commissioned.
- Keep experimental JNI/native-kernel and host-specific tuning isolated and deferred.
- Do not claim release-ready until runtime and import acceptance are complete.

## Definition of a good next contribution

A good contribution closes one coherent end-to-end slice, updates all dependent layers and canonical status docs, adds deterministic tests, runs relevant CI, and states exactly what remains runtime-pending. A code-only patch that leaves quests, generated artifacts, docs, validation or release behavior inconsistent is not complete.

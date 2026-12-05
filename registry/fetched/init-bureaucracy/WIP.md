# WIP — Implementation and Validation Backlog

**Handoff snapshot (2026-12-04):** 275 checked / 80 unchecked / 355 total checklist items (77.5%). This is source/checklist progress only, not runtime acceptance or release readiness. The bounded recursive Jar-in-Jar inventory is merged into `main` (PR #4; merge commit `fe20210a251cd0cdfbe2518c3ae48a0af25fef96`). Its CI passed, including 47 Python tests, but Forge's actual JarSelector selections and Maven dependency version-range semantics remain unevaluated. See [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md) for the paused-work snapshot and next-agent plan.

Use [`COHESION_MATRIX.md`](COHESION_MATRIX.md) for current cross-system ownership/status and [`COHESION_PROCESS_PROMPT.md`](COHESION_PROCESS_PROMPT.md) for future full-repository passes. This checklist retains chronological implementation sections; old entries are not proof of current runtime acceptance. Checked boxes mean source/configuration work is present; they do not imply Forge runtime acceptance.

## Chapter 1 — Outpost

### Progression gates and onboarding
- [x] Implement the one-time first-login cold-open kit in `kubejs/server_scripts/auto_setup.js`.
  - [x] Use `persistentData.getBoolean('bureaucracy_starter_given')` and set the flag after delivery.
  - [x] Grant 1 FTB Quests book, 1 Create Wrench, 2 Emeralds, and 16 Bread.
  - [ ] Verify clean-world delivery, repeat-login idempotency, and inventory-full behavior in Forge runtime.
- [x] Separate Chapter 1 wood recipe gates from Create processing registration.
  - [x] `chapter1_2_gates.js` removes manual plank output recipes and the vanilla shaped stick recipe.
  - [x] `recipes_manifest.json` owns Create cutting recipes for the eight Overworld wood families, Nether stems/hyphae, bamboo blocks, and sticks; `manifest_loader.js` registers them.
- [x] Disable vanilla smelting and blasting of raw iron and raw copper.
- [x] Gate the Schematicannon behind the Stamped Outpost Charter recipe.
- [ ] Verify Villager Workers native food-strike and work-resume behavior in the installed mod build; do not script this behavior in KubeJS.
- [ ] Confirm exact installed Minecraft, Forge, KubeJS, Create, Villager Workers, and FTB Quests versions. No manifest/version lockfile is currently present in the repository.
- [ ] Run a clean server recipe reload and inspect the KubeJS log for script or recipe errors.
- [ ] Test first login, repeat login, inventory-full delivery, and persistent flag behavior in a fresh world.
- [x] Static contract verifies all 43 Overworld/Nether/bamboo/stick cutting entries and their exact output counts. In-game recipe registration and actual output tests remain open below.
- [ ] Audit other mod/datapack recipes and Villager Workers job pathways for unintended progression bypasses.
- [x] Record the upstream Create 6.0.8 raw-iron crushing and splashing baseline, with pinned source paths and installed-version caveat, in `CHAPTER1_CREATE_RECIPE_BASELINE.md`.
- [x] Record the upstream Create 6.0.8 raw-copper crushing and splashing baseline, with the same version caveat and pinned source paths.
- [x] Record the upstream Create wheat-to-flour Millstone baseline and its output chance data; keep the exact installed build check open.
- [x] Correct manifest-driven dough smoking to call KubeJS 1.20.1 `event.smoking(result, ingredient)`; reject the invalid Create-addon smoking call in static audit.
- [x] Remove Create's default `create:splashing/wheat_flour` recipe before registering the manifest-owned flour-to-dough replacement, avoiding duplicate ownership.
- [x] Extend the static audit to require all 32 Overworld wood cutting variants (eight families, four log/wood forms each) with six-plank outputs.
- [x] Extend the static audit to require all eight Crimson/Warped stem and hyphae cutting variants with six-plank outputs.
- [x] Extend the static audit to require both bamboo-block variants and the plank-tag-to-four-sticks cutting recipe.
- [x] Extend the static audit to enforce the 45-entry Chapter 1 contract, including flour washing and two-bread smoking output.
- [x] Extend the static audit to lock the canonical manifest at 65 recipe entries, preventing unnoticed recipe-count drift.
- [x] Extend the static audit to verify manual plank, stick and bread crafting removal plus raw iron/copper furnace and blasting gates.

### Automation pipeline and failsafes
- [ ] Runtime-validate Create's built-in raw iron and copper crushing/splashing chains in the installed pack. Create already supplies these recipes in the documented 6.0.8 baseline; do not duplicate them in the manifest unless the installed build is missing them.
- [ ] Build the first food and worker-supply production loop for the five-villager Outpost.
- [x] Draft the Chapter 1 Smart Halt commissioning standard in `BLUEPRINT_MANIFEST.md`: Stockpile Switch at 95% -> Clutch -> restart at 75% -> Display Board showing exact text `!! OUTPUT FULL !!`.
- [ ] Configure and test the filter, thresholds, redstone wiring, Display Link and Display Board in a printed Forge schematic.
- [x] Chapter 1 structural template uses a 16x16 footprint, matching the project’s single-chunk template dimension requirement.
- [ ] Print the Outpost template with the Schematicannon and verify its origin/placement aligns to the claimed FTB Chunks grid in-game.
- [x] Add a regression test that the generated blueprint manifest contains the 95%/75% commissioning steps, exact `!! OUTPUT FULL !!` warning, and manual block-entity/wiring caveats.
- [x] Test that all nine structural template definitions include the Item Vault, Stockpile Switch, Clutch, Display Link and Display Board placement scaffold.
- [x] Add regression coverage that generated blocks for all nine templates are unique and remain inside each declared footprint.

### Quests and rewards
- [x] Draft the Chapter 1 FTB Quests Outpost chapter in `config/ftbquests/quests/chapters/chapter_1_the_outpost.snbt`.
- [ ] Validate the Chapters 1–3 quest files in FTB Quests Edit Mode; confirm all referenced item IDs exist in the installed pack.
- [x] Compile all 227 canonical quests (198 chapter + 15 Governance/recovery + 14 Corporate Hierarchy) into generated chapter SNBT and localization using deterministic FNV-1a IDs.
  - [x] Generate all nine main chapters, Governance & Recovery, and Corporate Hierarchy from `config/bureaucracy/Quests.md`.
  - [ ] Validate generated SNBT, dependencies, repeatability, item tasks, and command rewards in FTB Quests 1.20.1 Edit Mode.
- [x] Extend static quest checks to enforce all 227 canonical quest IDs, groups, titles, dependencies, task/reward item registrations and localization parity; live FTB Quests Edit Mode validation remains open.

## Chapter 2 — Hamlet
- [x] Include the Chapter 2 recipe gate for the Schematicannon in `chapter1_2_gates.js`.
- [x] Draft Chapter 2 FTB Quests chapter and link it to the Chapter 1 Outpost Charter gate.
- [ ] Validate its unlock/reward flow in-game.
- [x] Implement the source-level Chapter 2 water-wheel/agriculture progression contract: canonical Water Wheel, Large Water Wheel, Harvester, Millstone and Plough milestones are synchronized with generated quests/localization; upstream Create 6.0.8 recipe/actor baselines are documented without duplicating native recipes. Runtime assembly, crop handling, milling and farm throughput remain open in `CHAPTER2_AGRICULTURE_BASELINE.md`.

## Chapter 3 — Town

### Custom items and minting
- [x] Register `kubejs:blank_scrip`, `kubejs:city_coin`, `kubejs:stamped_charter`, `kubejs:brass_permit`, and `kubejs:overtime_edict` in `kubejs/startup_scripts/01_custom_items.js`.
- [x] Implement Blank Scrip shapeless crafting from paper and black dye.
- [x] Implement City Coin sequenced assembly with deploying and pressing steps.
- [x] Gate Create brass mixing behind the Brass Industrial Permit and return the permit as a catalyst.
- [x] Implement the Overtime Edict right-click effect: Haste II and Speed I for 60 minutes, consuming one edict.
- [x] Source-level registry parser test verifies each registered custom item is returned exactly once.
- [ ] Confirm custom item registration and generated texture loading in a clean Forge client.
- [ ] Test minting and brass recipes in-world, including permit return and sequenced assembly completion.
- [x] Extend the static recipe audit to require the two-stage City Coin Blank Scrip Deploying/Pressing sequence and the heated copper/zinc Brass Permit Mixing recipe with catalyst return.
- [x] Add asset-generator integration tests for creating 16x16 PNGs from registered items and preserving authored PNGs.
- [ ] Test Edict consumption, effects, duration, amplifier levels, and chat message.

## Shared validation and project hygiene
- [ ] Confirm all active scripts and recipe definitions against the exact installed mod versions.
- [ ] Complete fresh-world and multiplayer login tests.
- [ ] Verify recipe removals do not unintentionally remove required recipes from unrelated mods.
- [x] Enforce a final `// TODO: AI_RESUME` marker on every active gameplay KubeJS script (the immutable syntax reference is exempt); the Meta-Chain audit checks this.
- [x] Reconcile the README starter-kit description with the canonical `kubejs/server_scripts/auto_setup.js` onboarding path.


## Shared system and engine optimization
- [x] Add Create server-side contraption and train caps in `config/create-server.toml`.
- [x] Enable the specified ModernFix dynamic-resource, item-rendering, and entity-pose-stack mixins in `config/modernfix-mixins.properties`.
- [x] Lock in the required performance mod stack, blueprint construction rules, 95%/75% Smart Halt hysteresis, and 8GB–9GB JVM heap cap in `_RULES.md`.
- [ ] Verify the config keys against the exact installed Create and ModernFix 1.20.1 Forge builds, then test train assembly, contraption limits, rendering, and memory behavior in-game.
- [ ] Confirm every required performance mod is present at a compatible 1.20.1 Forge version in the packaged mod list.


## Advanced runtime and freight optimization
- [x] Register `kubejs:sealed_ore_crate` and `kubejs:sealed_ration_crate` startup items.
- [x] Add Chapter 6+ 64:1 Create compacting/cutting freight recipes for raw iron and bread.
- [x] Extend the Rust validator with recursive `kubejs/assets` PNG size warnings (>65,536 bytes) and a `maxBlocksMoved <= 256` Create config check.
- [x] Add the client startup adaptive memory profile for 4GB, 6GB, and 8GB+ client heap tiers.
- [x] Document advanced JVM/GC profiles, split-process mode, freight compression, additional performance tooling, and adaptive G1GC flags in `_RULES.md`.
- [ ] Validate recipe serialization and 64-item input/output counts in the installed Create + KubeJS Create builds.
- [ ] Validate `Client.options` OptionInstance access and all three RAM tiers in a Forge 1.20.1 client.
- [x] Run `tools/validator` formatting, tests, and repository validation in the Full Static Audit CI/local runner.
- [x] Validator fixture: SNBT bracket-like characters inside quoted text are ignored.
- [x] Validator fixture: unterminated SNBT strings are reported.
- [x] Validator fixture: duplicate structural IDs across separate files are reported.
- [x] Validator fixture: dependencies that do not resolve to a structural ID are reported.
- [x] Validator fixture: Create maxBlocksMoved=256 is accepted and 257 is rejected.
- [x] Validator fixture: a PNG larger than 65,536 bytes emits a VRAM warning.
- [ ] Confirm GraalVM Shenandoah/AppCDS support and compatibility of Radium Reforged, Smooth Chunk Save, Chunk Sending, and Spark with the packaged Forge 1.20.1 mod list.


## Infrastructure Setup
- [x] Add guarded Windows RAM-disk-to-disk mirror script with a 300-second interval.
- [x] Add guarded Linux tmpfs-to-disk rsync mirror script with a 300-second interval.
- [x] Add Windows High-priority /affinity 0A server launcher template.
- [x] Add Linux taskset CPU 2,3 server launcher template.
- [x] Document Tier 0 RAM-disk, affinity, AppCDS, and PGO architecture with safety and compatibility boundaries.
- [ ] Set and verify the actual RAM-disk mount/drive, backup path, and world folder on the target host.
- [ ] Test backup restoration from a consistent stopped-server snapshot; confirm RAM-disk loss recovery.
- [ ] Verify CPU topology and benchmark tick time with and without affinity pinning; configure IRQ affinity separately if justified.
- [ ] Validate GraalVM/JVM flags and AppCDS archive generation on the exact runtime. Native Image PGO remains a separate feasibility investigation for Forge.


## Sub-JVM Native Kernel and OS Tuning
- [x] Scaffold zero-dependency Rust bureaucracy_kernel cdylib with an in-place f32 supply-grid kernel.
- [x] Add null/zero-length pointer guards and unit tests for null safety and in-place scaling.
- [x] Update the required optimization stack to include Radium Reforged, Recipe Essentials, and LinearReader; ensure no Canary entry remains.
- [x] Document the planned DirectByteBuffer/JNI boundary and Windows 11 timer, dynamic-tick, core-parking, and GPU driver overrides.
- [x] Run `cargo fmt` and `cargo test` for `tools/native_kernel` in Full Static Audit CI.
- [x] Replace unsupported derived `Default` for the 60-byte padding array with explicit zero initialization and a regression test.
- [x] Build and inspect the release cdylib for the declared Windows x64 and Linux x64 targets. CI verifies PE/ELF architecture and the exported `solve_supply_grid` symbol; this does not authorize JNI integration or claim macOS/ARM support.
- [ ] Implement and review the future Forge JNI bridge, including direct-buffer lifetime, pointer bounds, synchronization, native library loading, and failure handling.
- [ ] Verify exact installed builds, dependencies, mixin/load compatibility, backup/restore and benchmarks for Radium Reforged, Recipe Essentials, and LinearReader. Public 1.20.1 candidate releases are documented in `BATCH_26_50_EXECUTION_LOG.md`; availability alone is not pack compatibility.
- [ ] Benchmark Windows timer resolution, dynamic tick, CPMINCORES, and javaw.exe GPU settings individually; record rollback values and reject regressions.

## Meta-Chain Rust Pre-Flight Toolchain
- [x] Create the `tools/meta_chain` Rust package with the specified image, serde, serde_json, walkdir, and rayon dependencies.
- [x] Add the VRAM Squasher: recursively scan `kubejs/assets/` and `resourcepacks/`, resize PNGs exceeding 64px in either dimension with Nearest filtering, and overwrite originals.
- [x] Add the static Recipe LUT generator at `kubejs/server_scripts/generated_recipe_lut.js`.
- [x] Add the JSON Mesh Culler for `kubejs/assets/bureaucracy/models/block/`, removing only qualifying interior faces missing a texture key or cullface property.
- [x] Add a Rayon-parallel CLI that runs all three stages and reports elapsed milliseconds.
- [x] Add mesh-culling unit tests for all six interior directions and outer-border preservation.
- [x] Document the required pre-launch command in `_RULES.md`.
- [x] Run Meta-Chain Rust formatting, `cargo check --all-targets`, Clippy, and unit tests with the stable CI toolchain; Full Static Audit and Meta-Chain QA passed on the current source head.
- [x] Run Meta-Chain generation on an ephemeral complete repository checkout and inspect its diff before accepting generated output. The latest artifact contains 25 reviewed 16x16 RGBA icons and nine parsed structural NBT templates; no block-model changes appeared in the generated diff. The workflow never applies generated files to the PR.
- [ ] Confirm the generated LUT's fixed entries match the live progression recipes and integrate `getO1Recipe` into an actual recipe consumer only after validating the KubeJS runtime/API.
- [ ] Validate culled block models in Minecraft; interior-face removal is a geometry heuristic and may alter intentional internal surfaces.
- [x] VRAM fixture: landscape textures retain aspect ratio when reduced to the 64px bound.
- [x] VRAM fixture: portrait textures retain aspect ratio when reduced to the 64px bound.
- [x] VRAM fixture: nearest-neighbor resizing does not blend source colors.
- [x] VRAM fixture: textures already within the bound are not rewritten.
- [x] VRAM fixture: extreme landscape and portrait ratios retain a minimum one-pixel dimension and never exceed 64px.
- [x] Mesh fixture: all six interior face directions are eligible for culling and removed in a model fixture.
- [x] Mesh fixture: configured interior faces with both texture and cullface metadata are preserved.
- [x] Mesh fixture: unconfigured faces touching the outer block boundary are preserved.
- [x] Mesh fixture: malformed JSON is rejected without overwriting the original model.



## Meta-Chain Pre-Flight Toolchain
- [x] Add the Rust Meta-Chain crate with the specified image, serde, serde_json, walkdir, and rayon dependencies.
- [x] Add nearest-neighbor 64px texture downscaling for `kubejs/assets/` and `resourcepacks/`.
- [x] Add generation of the specified static recipe lookup helper at `kubejs/server_scripts/generated_recipe_lut.js`.
- [x] Add JSON model face culling for eligible internal faces in `kubejs/assets/bureaucracy/models/block/`.
- [x] Run all three Meta-Chain stages concurrently through Rayon and report execution time.
- [x] Resolve Meta-Chain asset paths from Cargo's manifest directory when invoked from `tools/meta_chain/`.
- [x] Document the required `cargo run --release` pre-flight command.
- [x] Run Meta-Chain Cargo build/tests and the full generator on a disposable repository copy; inspect the generated texture, structure, SNBT and LUT outputs. The generated artefacts remain review-only and are not auto-committed.
- [ ] Wire the generated recipe LUT into actual recipe lookup call sites only after a separate compatibility and correctness review; current generation does not alter KubeJS recipe execution.

## Worker, JNI, and Optional Tuning Corrections
- [x] Explicitly ban MineColonies and require Villager Workers; document native food-strike AI as mod-owned behavior.
- [x] Add a disabled JNI placeholder and defer Java/JNI integration until Chapter 6 profiling proves a bottleneck.
- [x] Move CPU-affinity launchers and host-specific timer, boot, power-plan, and GPU overrides into the optional extreme-tuning directory.
- [ ] Verify the exact installed Villager Workers mod/version and confirm its native food-strike behavior in-game.


## Chapter 4 — Factory District & Steam Engines

- [x] Register `kubejs:boiler_license` as the Industrial Boiler License.
- [x] Remove existing Steam Engine output recipes and add the specified shaped recipe with the Boiler License retained as a reusable catalyst.
- [x] Add the four sequential Chapter 4 FTB Quests with 16-character hexadecimal chapter, quest, task, and reward IDs.
- [x] Link the Boiler License quest to Chapter 3's Brass Age quest and chain all Chapter 4 quests.
- [x] Add English quest titles and the requested subtitles.
- [x] Resolve pre-existing FTB Quests ID collision by remapping the Governance Tax Shop chapter and its quests to the E-prefixed ID range.
- [ ] Validate the recipe reload and confirm the license remains in the crafting grid after crafting in Forge 1.20.1.
- [ ] Validate Chapter 4 SNBT in FTB Quests Edit Mode; confirm every item ID and reward is available in the installed Create build.
- [ ] Confirm whether the Steam Engine task can enforce a Level 9 assembled engine; current item task checks possession of a Steam Engine item, not its assembled structure/level.
- [x] Supersede obsolete Precision Mechanism quest subtitle check: the current canonical 227-quest Markdown source and generated quest localization contain no Precision Mechanism quest/subtitle to validate. Re-open only if a dedicated quest is added.


## Chapter 5 — Railway Boom

**Quest verification limits:** FTB Quests item tasks verify inventory possession, not recipe provenance or built contraptions. The Sturdy Sheet task does not prove the Obsidian → Lava spout processing chain; the Track/Controls/Train Door tasks do not prove a locomotive was assembled; and Schedule/Track Signal tasks do not prove a working freight route. The `maxBogeyCount <= 12` text is a player reminder, not an enforced train-size rule.


- [x] Register `kubejs:railway_charter` and `kubejs:logistics_edict` with the specified names, stack size, and glow.
- [x] Remove default Train Controls recipes and gate `create:controls` behind a reusable Railway Charter.
- [x] Remove default Track output recipes and add the requested one-loop Create Sequenced Assembly producing 8 Tracks from Smooth Stone Slabs.
- [x] Add the Express Rail Priority right-click handler: consume one edict, grant Speed II and Saturation, and send the gold enactment message.
- [x] Add five Chapter 5 FTB Quests with the requested dependency graph, positions, item counts, rewards, and +16 FTB Chunks command reward.
- [x] Add Chapter 5 English chapter/quest titles and requested subtitles.
- [x] Use unique 16-character uppercase hexadecimal chapter, quest, task, and reward IDs.
- [ ] Validate recipe serialization/reload in the exact Forge 1.20.1 KubeJS + Create build; confirm the retained Charter and track assembly complete as intended.
- [ ] Validate all referenced Create item IDs, FTB Quests SNBT, dependencies, and the elevated FTB Chunks command reward in-game.
- [ ] Test Edict consumption, Speed II duration, saturation pulse, and message. Note: Saturation is an instant effect; a 72,000-tick duration does not make it persist for 60 minutes.
- [ ] Build and test regional freight stations, loading/unloading, chunk boundaries, and maxBogeyCount <= 12 under realistic chunk-loading conditions.


## Chapter 6 — Bureaucracy & Mass Storage

- [x] Register `kubejs:storage_charter` and glowing, 16-stack `kubejs:audit_edict`.
- [x] Preserve the existing 64:1 sealed ore/ration crate compacting and cutting recipes.
- [x] Remove default Create Item Vault output recipes and add the two-vault Charter-gated shaped recipe with the Charter retained.
- [x] Add an optional Tom's Simple Storage terminal gate guarded by `Platform.isLoaded('toms_storage')`, including the retained Storage Charter.
- [x] Add the one-loop leather Sequenced Assembly line with two paper deployments and pressing, producing 2 Books.
- [x] Add the Supply Chain Audit Edict handler: consume one edict, grant Haste II and Night Vision for 60 minutes, apply Saturation, and send the gold enactment message.
- [x] Add five Chapter 6 FTB Quests with the requested dependencies, positions, tasks, rewards, and +16 FTB Chunks command reward.
- [x] Add Chapter 6 English titles and subtitles; all new chapter, quest, task, and reward IDs use 16-character uppercase hexadecimal.
- [x] Confirm Governance Tax Shop already uses chapter ID `E000000000000000`; no further ID remap was required.
- [ ] Validate Create Item Vault and optional Tom's Simple Storage recipe IDs/ingredients against the exact installed mod builds; confirm recipe reload and Charter catalyst retention.
- [ ] Validate the Sequenced Assembly output and 64:1 freight recipe serialization in-game.
- [ ] Validate Chapter 6 SNBT and all item IDs in FTB Quests Edit Mode; test the elevated FTB Chunks reward.
- [ ] Test Audit Edict consumption and effect behavior. Saturation is instant in Minecraft; a 72,000-tick duration does not make it last 60 minutes.
- [ ] Implement and test the full cake production chain and digital-storage integration; current Chapter 6 gates cover books, vaults, and optional terminal crafting but do not implement a cake recipe or configure digital storage.


## Late-Game Macro-Optimization & NBT Hygiene
- [x] Lock in Chapters 7–9 Bulk Pallet Processing, demand-driven outpost sleep, and zero-NBT bulk-item standards in _RULES.md.
- [x] Extend Meta-Chain Recipe LUT stage with static NBT hygiene scanning across KubeJS server/startup JavaScript files while preserving generated_recipe_lut.js output.
- [x] Add Rust unit tests for .withNBT( detection, inline payload detection, comment exclusion, unlisted-item exclusion, and line reporting.
- [x] Run cargo fmt --manifest-path tools/meta_chain/Cargo.toml --check and cargo test --manifest-path tools/meta_chain/Cargo.toml with the target Rust toolchain. The template/multiline scanner fixtures pass in Meta-Chain Rust QA.
- [x] Run `cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --generate` and the read-only `--audit` on the disposable checkout; manually inspect the uploaded LUT, SNBT, texture and model diff before accepting output. The workflow does not modify the PR.
- [x] Add current NBT helper fixtures: executable template interpolation, inert template-literal text, multiline `Item.of` inline NBT, multiline `.withNBT` chains, and comments/strings are covered by Meta-Chain tests. Add further fixtures only if a new helper API is actually discovered during exact Forge/KubeJS runtime review.
- [ ] Prototype and benchmark the Chapter 7 train wake/sleep control circuit. `CHAPTER7_TRAIN_WAKE_SLEEP_DESIGN.md` now includes a test-only Rust reference model with nine CI cases for 95%/75% hysteresis, safe sleep, pre-arrival wake, loaded/station-ready approach gating, stale-schedule fail-safe, train occupancy, and restart confirmation. This validates the abstract state machine only; the physical Redstone/FTB Chunks prototype, live train/chunk-boundary tests, two-train contention and MSPT benchmark remain open.


## Low-Level Rust Meta-Chain & Hardware-Agnostic Stack
- [x] Replace string-key Recipe LUT generation with frozen integer ITEM_ID_MAP and flat Int32Array hash tables; retain the bulk-item NBT hygiene audit.
- [x] Add parallel SNBT minifier scanning config/ftbquests/quests recursively and writing compact path-preserving previews to build/meta_chain/snbt_minified.
- [x] Preserve source FTB Quest SNBT files unchanged; minified output requires deliberate review/promotion before game use.
- [x] Add 64-byte aligned SupplyNode to the native kernel without changing solve_supply_grid FFI signature.
- [x] Add optional Windows GPU guard to disable Nvidium when no NVIDIA adapter is detected.
- [x] Document mandatory cross-vendor rendering and expanded Forge 1.20.1 performance stack, optional Nvidium policy, and performance verification thresholds.
- [x] Add README hardware/GPU compatibility instructions.
- [x] Run cargo fmt --manifest-path tools/meta_chain/Cargo.toml --check and cargo test --manifest-path tools/meta_chain/Cargo.toml in CI.
- [x] Run native-kernel formatting and unit tests in Full Static Audit CI.
- [x] Build the cdylib for the declared Windows x64 and Linux x64 targets and inspect the PE/ELF architecture plus exported C symbol. JNI remains deferred until Chapter 6 profiling proves a bottleneck.
- [x] Complete static/binary review of the latest compact Meta-Chain artifact. Twenty-five generated 16x16 RGBA item icons were inspected at native/enlarged scale; all 14 minified SNBT previews have balanced strings/brackets and 710 unique ID occurrences. The new Rust NBT parser validates all nine generated structures at `DataVersion 3465`, including dimensions, namespaced palette entries, optional Properties compounds, palette indices, unique in-bounds positions, entity lists and block-entity payload types. All nine passed; each has zero entity and block-entity payloads and is a marker/scaffold, not a functioning Create machine. The generated LUT passes Node syntax checking; no model files changed in the artifact and no generated output was committed.
- [ ] Finish FTB Quests semantic/Edit Mode review, physical Schematicannon printing, machine layout/commissioning, block-entity/filter/redstone setup, and LUT mapping against a real recipe consumer.
- [ ] Verify the LUT's item-ID contract with a real KubeJS recipe consumer before wiring it into runtime lookups.
- [ ] Validate every expanded performance mod against exact Forge 1.20.1 versions, side requirements, dependencies, and mixin conflicts.
- [x] Test gpu_guard.ps1 on NVIDIA, Intel/AMD-only, query-failure, pre-existing-disabled-file and missing-mods-directory scenarios using mocked Windows PowerShell 5.1 adapters. Dedicated Windows Tooling Tests CI passed.
- [ ] Benchmark MSPT, 1% low FPS, GC maximum pause, and dedicated VRAM against the documented workload rubric.

## Chapter 7 — The Metropolis
- [ ] Prototype multi-train gridlock management and scheduled chunk-loading. `tools/meta_chain/src/train_wake_sleep.rs` now has 10 test-only cases, including exclusive single-track ownership: a second train cannot acquire an occupied block, a non-owner cannot release it, and the next train may reserve after release. This is not yet a multi-block route graph, deadlock detector, FIFO dispatcher, or Create runtime integration; physical relay/circuit commissioning and two-train Forge contention remain open. See `CHAPTER7_TRAIN_WAKE_SLEEP_DESIGN.md` and `BATCH_51_75_EXECUTION_LOG.md`.


## Questbook UI & Release Packaging
- [x] Set FTB Quests defaults to rounded-square nodes, 0.5d grid scale, and flexible progression.
- [x] Style Chapter 1–6 gates as 1.5d octagons and Charter/Permit purchases as 1.25d hexagons; Chapter 3 shared-ID conflict resolved in favor of Gate styling.
- [x] Add Slate & Brass resource-pack metadata, localized item names, and client lore tooltips for all 12 custom civic items.
- [x] Add fail-closed `meta_chain --release` staging: requires a supplied installed mods directory with at least one JAR; missing/empty directories are rejected.
- [x] Run Cargo formatting and unit tests in Meta-Chain Rust QA run #42. Historical release staging in that run had no installed mod JAR inventory and is not a verified distributable package.
- [ ] Inspect the staged directory/manifest and import-test both launcher formats using a real installed mod set.
- [ ] Validate FTB Quests shapes, KubeJS client tooltip API, resource-pack metadata, and UI mod compatibility in Forge 1.20.1.


## Chapters 7–9, FancyMenu v3 & Synthetic QA Harness
- [x] Register six stateless endgame items and localized display names in the KubeJS namespace.
- [x] Add gold/aqua tooltips for all six endgame items.
- [x] Add 64:1 Industrial Alloy and Solid-Fuel pallet compacting/cutting recipes.
- [x] Gate four Track Signals behind the reusable Metropolis Charter.
- [x] Add the four-loop Capital Monument Core Sequenced Assembly using two pallet inputs and a Precision Mechanism (no mandate Deployer jam).
- [x] Add the 60-minute Sovereign Overdrive event handler and document Saturation's instant-effect behavior.
- [x] Add Chapters 7, 8, and 9 FTB Quests SNBT and English localization with unique 16-character uppercase hexadecimal IDs.
- [x] Add FancyMenu v3 dark-slate title layout with centered title, live CPU/GPU telemetry, and hidden branding/splash widgets.
- [x] Add permission-level-2 /bureaucracy_bench kit 1–9 and Spark profile subcommands.
- [x] Preserve the existing Governance Shop E-prefixed IDs; they do not collide with Chapters 4 or 9.
- [x] Reconcile Corporate Hierarchy City Coin costs with the canonical `Quests.md`: the actual rung tasks are 500, 2,500, 15,000, and 50,000 coins, not the stale 25,000 / 50,000 / 100,000 values. Static contracts now lock costs, prerequisites, promotion items, and the seven repeatable paper reissues; in-game earning rate and progression balance remain open.
- [ ] Run cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --release, then validate the staged package and run the in-game benchmark harness.
- [ ] Validate Create multi-output Cutting, Track Signal catalyst retention, Sequenced Assembly loop consumption, item IDs, FancyMenu v3 layout parsing, and KubeJS command/tooltip registration on the exact Forge 1.20.1 build.
- [ ] Commission Chapter 6 cake production and optional digital-storage integration. `CHAPTER6_CAKE_AND_STORAGE_INTEGRATION.md` documents Charter-first progression, vanilla cake/Mechanical Crafter layout and optional Tom's Storage boundaries; bucket return, 32-cake buffer, terminal network and restart tests remain open.

Release manifest target version is now 1.0.0-rc1; this is a release-candidate label, not evidence that runtime QA or the blocked City Coin quest costs have been resolved.


## Smart Sync v2 — Auto-Discovery & Rollback
- [x] Add zero-external-CLI Windows PowerShell 5.1+ tools/sync_pack.ps1.
- [x] Resolve instances using saved state, current folder context, standard launcher roots, launcher_profiles.json gameDir values, ranked candidates, and a native FolderBrowserDialog fallback.
- [x] Add GitHub commit-SHA fast path, optional GITHUB_TOKEN / secure masked prompt persistence, -Force and -Rollback.
- [x] Snapshot config/kubejs/resourcepacks/schematics, retain the newest three snapshots, and automatically restore on extraction, copy, or integrity failure; snapshots retain the previous branch/SHA and rollback restores that state to avoid stale fast-path skips.
- [x] Restrict archive overlay to config/kubejs/resourcepacks/schematics; preserve saves, options.txt, servers.dat, and mod binaries.
- [x] Add reversible Nvidium GPU guard filename state, SNBT ordered-bracket audit, and a LevelEvents.tick policy audit across every gameplay script; no entity_sweeper.js exception.
- [x] Add javaw.exe detection and clipboard /reload helper.
- [x] Document Quick Local Sync (No Git Clone), auto-discovery, -Force, -Rollback, token handling, and protected directories in README.
- [ ] Complete Smart Sync Windows PowerShell 5.1 acceptance. CI now covers saved instance path, all five launcher-root paths, same-SHA/`-Force`, three mocked discovery cases (unique best score, equal-score picker selection, and cancelled selection without state mutation), and nine ZIP archive safety cases. The actual WinForms FolderBrowserDialog on Windows 10/11 and real public/private GitHub authentication/access still need interactive/credentialed validation. See `SMART_SYNC_DISCOVERY_TESTS.md` and `SMART_SYNC_ARCHIVE_SECURITY.md`.
- [x] Test successful deployment, injected copy failure auto-rollback, manual -Rollback without network, three-snapshot pruning, and absent-before-sync directories. Ten deterministic Windows PowerShell 5.1 sync discovery/deployment scenarios pass in Windows Tooling Tests CI.
- [x] Add explicit restore/rollback coverage for active and pre-disabled Nvidium filenames. `Restore-NvidiumFilenames` reconciles snapshot names without overwriting collisions; Windows PowerShell 5.1 CI passes five isolated snapshot rollback scenarios.
- [x] Complete Full Static Audit for offline-validator fixtures covering malformed/mismatched SNBT brackets, comment/string false positives, whitespace-separated unauthorized tick hooks, executable template interpolation, and the forbidden `entity_sweeper.js` filename. Full Static Audit passed including Rust tests, offline-validator tests, repository validation, Clippy, Biome and Taplo.


## One-Click Sync Executable
- [x] Add a C# console launcher that embeds the PowerShell sync engine; extract it to a stable Local AppData path so SHA and instance state persist between runs.
- [x] Add a Windows GitHub Actions build workflow and publish the executable as the `sync-latest` prerelease asset.
- [x] Replace manual PowerShell setup instructions with double-click EXE usage and advanced command-line switches.
- [ ] Verify the GitHub Actions build and release asset; download and test on Windows 10/11.
- [x] Compile the sync executable in Windows CI for pull requests; main-branch builds publish the prerelease asset.
- [ ] Test double-click console visibility, automatic instance discovery, folder picker, token prompt, sync fast path, Force, rollback, and nonzero error exit behavior.


## v1.0.0-rc2 — Starting Territory, Structural Templates & Modrinth Resolution

- [x] Guard optional Chunky commands with `Platform.isLoaded('chunky')`; reduce pre-generation radius to 1000 blocks (~12,300 chunks), centered at 0,0.
- [x] Automatically request +4 FTB Chunks claim capacity and +4 force-load capacity on first login, then claim the starting factory as four radius-0 chunks at X/Z anchors `(8,8)`, `(24,8)`, `(8,24)`, `(24,24)`; per-grant and per-chunk persistent flags allow missing steps to retry. Legacy radius-32 claims are preserved and users are warned to inspect them manually; no existing claim is auto-deleted.
- [x] Clarify all nine generated NBT assets as 16x16 / 32x32 Structural Layout Templates, not finished Create contraptions. Document post-print 95% stop / 75% resume Stockpile Switch configuration and Display Link pairing.
- [x] Add SHA-1 and SHA-512 hashing, batched Modrinth SHA-512 resolution, Modrinth index file entries, and local overrides/mods fallback for JARs not found on Modrinth.
- [x] Add `--mods-dir <path>`; default to `./mods` when present, with an optional repository-local `mods/` fallback.
- [x] Bump release metadata to `1.0.0-rc2`; update README and sync notes.
- [ ] Fresh-world runtime-test the four `ftbchunks admin claim_as <team/player-name> 0 <x> <z>` calls against the exact installed FTB Chunks/FTB Teams JARs; verify precisely chunks `(0,0)`, `(1,0)`, `(0,1)`, `(1,1)`, capacity grants, retry behavior, and the returning-player legacy-claim warning. Source-level radius-32 geometry has been corrected; game acceptance remains open.
- [ ] Verify Chunky pre-generation completion, disk usage, and MSPT on a representative low-end host; 1000-block radius is a bounded target, not a guaranteed quick run.
- [ ] Run the generated templates through Create's Schematicannon in Forge 1.20.1; configure/test Smart Halt thresholds, redstone clutch wiring, and Display Link/Board pairing after printing.
- [ ] Supply verified CurseForge projectID/fileID pairs before treating `dist/curseforge/manifest.json` as upload-ready; Modrinth hashes cannot supply CurseForge identifiers.
- [ ] Run `cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --release` with a real launcher `mods/` directory; import-test the resulting .mrpack and CurseForge package. The packager now rejects unsafe Modrinth/local-fallback filenames and case-insensitive collisions (eight release.rs regression tests covering filename safety, traversal, collisions, fallback, atomic replacement and symlinks), and release mode validates a non-empty installed JAR directory before any generator runs (two main.rs preflight tests). Actual package staging/import still needs the user's installed mod inventory.
- [x] Keep launcher heap allocation as an explicit player setting (4GB–10GB); README and `_RULES.md` document manual launcher selection and explicitly avoid claiming cross-launcher automatic RAM tuning.
- [ ] Complete final in-game Forge/KubeJS/FTB Quests/Create runtime verification on the host environment.


## v1.0.0 — Data-driven compiler foundation (implementation, not runtime release sign-off)

- [x] Add config/bureaucracy/recipes_manifest.json with 65 manifest entries spanning Chapters 1–9, including migrated custom Create processing recipes and representative schematic-enabled entries.
- [x] Add manifest_loader.js; migrate custom Create processing recipe registration out of chapter scripts while retaining vanilla removals and progression/crafting gates in their original files.
- [x] Preserve the Brass Permit catalyst by including it in both the mixing inputs and outputs.
- [x] Add the canonical config/bureaucracy/Quests.md outline: 22 quests for each of nine chapters plus 15 Governance/recovery and 14 Corporate Hierarchy quests (227 total).
- [x] Add quest_compiler.rs with FNV-1a slug IDs, structural ID collision detection, missing-slug checks, item namespace validation, DAG cycle detection, depth-based X layout, centered sibling Y layout, and FTB Quests localization output.
- [x] Wire the quest compiler into the Meta-Chain pre-flight.
- [x] Run Cargo formatting/tests and compile all 227 quests through the Meta-Chain in CI.
- [ ] Validate generated SNBT in FTB Quests Edit Mode.
- [x] Verify all 227 generated FNV quest IDs preserve permanent slugs; the audit rejects slug changes without a generated-ID migration. Document the mandatory full-world backup, explicit old→slug→new mapping and duplicate-world acceptance procedure in `FTB_QUEST_ID_MIGRATION.md`. Existing-world migration remains unverified and must not be run on the only copy of a save.
- [ ] Upgrade schematics.rs to compile each build_schematic: true manifest entry into the three specified physical archetypes with verified Create BlockEntity NBT, orientation, containment, Smart Halt redstone and exact block counts.
- [x] Emit schematics/BLUEPRINT_MANIFEST.md with manifest recipe references, template dimensions, and per-block counts (the nine templates remain structural, not per-recipe Create contraptions).
- [ ] Implement /bureaucracy_bench verify_all only after installed KubeJS/Minecraft APIs for loading and placing external structure NBT and inspecting vault inventories are confirmed; test the 100-tick one-shot result in Forge 1.20.1.
- [ ] Run recipe reload, Create Schematicannon placement, Smart Halt 95%/75% behavior, catalyst retention, feedback-loop routing, and output-vault physics tests in a real Forge 1.20.1 instance.

**Release status:** v1.0.0 compiler foundation is committed as implementation work. It is not runtime-complete and must not be tagged as a finished release until all unchecked integration and physics tests pass.

- Meta-Chain recipe LUT now reads the JSON manifest; recipes with more than three independent inputs are explicitly skipped by the fixed three-input LUT (the four-input Capital Monument sequence is one such entry). The KubeJS manifest loader still registers those full recipes; the LUT is a helper, not the recipe authority.

## Corporate Management Hierarchy — Seven Rungs

- [x] Register six stateless promotion credentials and the Provincial Tribute item; Sovereign CEO Decree glows.
- [x] Add gold/aqua tooltips describing promotion unlocks, reusable credential behavior, and off-screen workforce delegation.
- [x] Add five manifest-driven Create recipes: Crew Boss ration delegation, Department Manager ration delegation, provincial imports, VP Council tribute conversion, and Sovereign CEO fuel-pallet assembly.
- [x] Add dedicated Group 2 Corporate Hierarchy FTB Quests chapter with seven promotion rungs spanning Chapters 1–9 and seven repeatable Lost Promotion Reissue quests.
- [x] Use deterministic FNV-1a 64-bit IDs for 14 quest nodes and their task/reward/command structures; verify no collisions against current chapter SNBT IDs.
- [x] Extend /bureaucracy_bench kit 2–9 with corresponding promotion credentials and Provincial Tribute.
- [ ] Validate item display names, Create recipe reload, catalyst-return behavior, FTB Quests dependencies/commands/repeatability, and Group 2 rendering in Forge 1.20.1.
- [x] Refine Sovereign CEO Sequenced Assembly: deploy the Sovereign CEO Decree as the gate, deploy City Coin as the requested executive input, then press the Provincial Tribute in one loop; return the decree as a reusable output.
- [ ] Test FTB Chunks +8 force-load command reward with the installed FTB Chunks version.
- [ ] Confirm all referenced Create/KubeJS item IDs exist in the shipped mod versions.

**Implementation note:** Crew/Department ration delegation uses Create Mixing, not Cutting/Pressing, so the badge can be returned as an output. No NPCs, extra pathfinding entities, or worker AI scripts are added.

## MASTER_SPEC_V1 — implementation and audit status

- [x] Save the consolidated specification as `MASTER_SPEC_V1.md`.
- [x] Fix adaptive-memory startup timing with a guarded one-shot `ClientEvents.tick` handler.
- [x] Remove automatic Chunky startup and add explicit operator-only `/bureaucracy_bench pregen`.
- [x] Add raw ore/log/wheat/bread guidance tooltips and non-blocking furnace hints.
- [x] Extend canonical `Quests.md` to 227 quests: 198 chapter, 15 governance/recovery, 14 corporate.
- [x] Extend FNV quest compiler for `@corp:`, multiple item rewards, command rewards, and Group 2 corporate chapter output.
- [x] Regenerate all nine chapter SNBT files, Governance, Corporate Hierarchy, and FTB Quests localization from canonical slugs.
- [x] Add Rust static audit for registry parity, all 13 catalyst recovery paths, returned manifest catalysts, banned script patterns, and SNBT ID uniqueness.
- [x] Add Biome/Taplo configuration, PowerShell audit runner, and Full Static Audit workflow.
- [x] Normalize management manifest catalysts; provincial imports use Regional Governor Commission only, returned in outputs.
- [x] Add City Coin as a deployed input in Sovereign CEO sequenced assembly and return the CEO Decree.
- [x] Align FancyMenu title metadata with the requested v3 `layout_meta` / `renderorder` fields.
- [x] Historical baseline: Full Static Audit #29 passed Clippy, tests, Meta-Chain audit, Biome, and Taplo (pre-cohesion commit `be03e913`).
- [x] Historical baseline: Meta-Chain Rust QA #42 passed release staging and artifact upload (`47044067306`, pre-cohesion commit `8471718`).
- [ ] Generate per-manifest-entry physical Create schematics and BOM; current nine assets remain chunk-aligned structural layout templates, not working contraptions.
- [x] Add operator-only `/bureaucracy_bench verify_all` for registered-item, manifest-reference, and generated quest/schematic artifact presence checks.
- [ ] Extend `verify_all` with live StructureTemplateManager placement and inventory/physics checks only after exact APIs are verified against installed KubeJS/Forge; do not fake physics results.
- [ ] Verify the FTB Chunks +8 command reward, Create catalyst return, recipe reload, and FTB Quests Group 2 rendering in-game.
- [ ] Populate a mod lockfile only after a real Forge 1.20.1 mods directory or verified project slugs/IDs are supplied.
- [ ] Validate FancyMenu v3 syntax in the installed client.
- [ ] Run the final release packager and import-test both launcher formats.

**Constraint decisions:** Do not implement the global item-drop sweeper because `_RULES.md` prohibits aggressive global item despawn. Keep the repository-mandated 16x16 / 32x32 chunk-aligned blueprint footprints rather than the conflicting 16x6x10 master-spec dimensions. Do not claim `v1.0.0-audited-release-ready` until all remaining static and runtime checks pass.

**Historical CI baseline (pre-cohesion):** Meta-Chain Rust QA #42 (`47044067306`) passed formatting and tests. Its release-layout artifact was staged without a supplied installed mods directory; it is not a verified package and must not be treated as one. Full Static Audit #29 (`47044284322`) passed formatting, Clippy, tests, Meta-Chain audit, Biome, and Taplo on code commit `be03e913`. These runs predate the current repository-wide cohesion branch and do not validate its changes. See `COHESION_AUDIT_REPORT.md` and the current pull-request checks for current validation. Forge/Create/FTB Quests/FancyMenu runtime acceptance remains outstanding.


- [x] Separate Meta-Chain read-only `--audit` from mutating `--generate` / `--release` workflows; add mode-selection regression tests.
- [x] Make Rust formatting verification read-only in CI and the local audit runner.
- [x] Pin Biome 2.6.10, migrate its config schema/preset, and add Clippy checks for the validator and native kernel.
- [x] Add CI scanners for CodeQL (Actions, JavaScript/TypeScript, Rust) and Semgrep Community Edition; Semgrep 1.188.0 is pinned and `--error` makes findings fail CI.

- [x] Make Meta-Chain `--audit` read-only; generation is explicit via `--generate` and the no-argument generation mode.
- [x] Remove write-mode `cargo fmt` from both CI audit workflows and the local audit runner; apply rustfmt once to committed Rust sources.
- [x] Add Clippy coverage to all three Rust crates; fix the test-module ordering and mark the raw-pointer native FFI entrypoint `unsafe` on the Rust side.
- [x] Pin all third-party GitHub Actions to immutable SHAs after Semgrep flagged mutable tags; current Semgrep scan reports zero findings.
- [x] Add CodeQL scanning for GitHub Actions, JavaScript/TypeScript and Rust; first results still being checked.
- [x] Add Windows PSScriptAnalyzer 1.25.0 to sync-engine CI; parser, analyzer and launcher build passed on the previous validation snapshot.
- [x] Publish world-save backups only after a temporary ZIP is fully created; warn when a Java process is active because a live save is not a guaranteed consistent snapshot.

## Latest implementation batch — 2026-12-03
- [x] Consolidate first-join kit delivery into `auto_setup.js`; retain `starter_kit.js` as a non-executing compatibility placeholder to prevent duplicate grants.
- [x] Add operator-only `/bureaucracy_bench verify_all` checks for the 21 core custom items, manifest-referenced custom items, nine generated schematic files, eleven generated quest files, and FTB Quests mod presence.
- [x] Add timestamped world-save ZIP backups (10 newest retained) and `latest.log` error scanning to `tools/sync_pack.ps1`.
- [x] Add optional Java 21 Generational ZGC launcher arguments in `config/jvm_args_java21.txt`; document that ZGC is not zero-pause and `AlwaysPreTouch` increases startup/memory costs.
- [x] Add deterministic Rust-generated 16x16 RGBA item icons for registered custom items; generator preserves existing custom textures and runs before static audit.
- [x] Update adaptive memory option access to the Minecraft 1.20.1 `OptionInstance()` accessors.
- [x] Re-run Meta-Chain, offline validator, Biome, Taplo, Windows PowerShell, generation, native-kernel and security CI after review hardening; all seven workflows passed on implementation head `e29da4ba5684640a85276d27e78def7098f890b9`.
- [ ] Run `/bureaucracy_bench verify_all` in a Forge 1.20.1 instance after generating/copying schematic NBT outputs; then verify actual quest progression and schematic physics in-game.


## Latest implementation batch — 2026-12-03 (continued): late-game contracts

- [x] Lock Chapter 4 andesite-alloy pressing to one iron sheet in the canonical manifest.
- [x] Lock Chapter 4 gravel splashing to one flint in the canonical manifest.
- [x] Lock Chapter 5 track sequenced assembly to smooth-stone-slab and iron-nugget inputs with eight tracks as output.
- [x] Lock Chapter 6 ore-crate packing to 64 raw iron per sealed crate.
- [x] Lock Chapter 6 ore-crate unpacking to exactly 64 raw iron.
- [x] Lock Chapter 6 ration-crate packing to 64 bread per sealed crate.
- [x] Lock Chapter 6 ration-crate unpacking to exactly 64 bread.
- [x] Lock Chapter 6 book assembly to two leather/paper Deploying steps followed by Pressing, yielding two books.
- [x] Lock Chapter 7 alloy-pallet packing to 32 brass ingots plus 32 sturdy sheets.
- [x] Lock Chapter 7 alloy-pallet unpacking to the exact 32 + 32 component return.
- [x] Lock Chapter 8 fuel-pallet packing to 32 coal blocks plus 32 dried-kelp blocks.
- [x] Lock Chapter 8 fuel-pallet unpacking to the exact 32 + 32 component return.
- [x] Lock Chapter 9 Monument Core inputs, output, transitional railway casing, and four-loop count.
- [x] Lock the Monument Core's four ordered Deploying/Pressing sequence stages and exact inputs.
- [x] Lock Crew Boss ration Mixing to return the Crew Boss Badge catalyst.
- [x] Lock Department Manager ration Mixing to return the Department Manager Seal catalyst.
- [x] Lock Regional Governor imports to consume 16 City Coins and return the Governor Commission catalyst.
- [x] Lock VP tribute conversion to return the VP Council Charter catalyst and produce the defined coin/pallet output.
- [x] Lock Sovereign CEO fuel assembly to deploy the CEO Decree and City Coin inputs, then return the decree catalyst.
- [x] Lock the seven Corporate Hierarchy rungs, their canonical prerequisites/costs/rewards, command permission, and seven repeatable paper reissues.


## Latest implementation batch — 2026-12-03: quest compiler hardening (25 checks)

- [x] Enforce the three approved permanent quest slug namespaces: `@chN:`, `@gov:`, and `@corp:`.
- [x] Reject chapter slug numbers outside the supported Chapter 1–9 range.
- [x] Require lowercase ASCII slug tokens containing only letters, digits, and underscores.
- [x] Reject malformed local slug identifiers, including empty values and unsupported punctuation.
- [x] Reject empty quest titles.
- [x] Reject control characters in quest titles.
- [x] Reject quest blocks without at least one item task.
- [x] Reject quest blocks without at least one item reward.
- [x] Validate item IDs as non-empty namespaced identifiers and require positive integer counts.
- [x] Reject empty dependency lists and empty dependency entries.
- [x] Reject repeated `requires:` fields within a quest.
- [x] Reject duplicate dependency references inside one `requires:` field.
- [x] Reject self-dependent quest nodes before graph layout.
- [x] Reject dependencies that do not resolve to a permanent quest slug.
- [x] Reject dependency cycles in the canonical quest DAG.
- [x] Accept command rewards only when they use a non-empty slash-prefixed command.
- [x] Reject empty command reward values.
- [x] Reject command reward text without a leading slash.
- [x] Reject repeated command reward fields.
- [x] Require an actual command reward whenever `elevate_perms` is enabled.
- [x] Reject duplicate `elevate_perms:` fields.
- [x] Parse explicit true/false values for `repeatable` and `elevate_perms` rather than silently ignoring false.
- [x] Reject malformed boolean values for quest flags.
- [x] Reject repeated `repeatable:` fields.
- [x] Enforce FTB Quests task consumption semantics: repeatable tasks do not consume items; one-shot tasks do.


## Implementation batch — 2026-12-03: next 25 backlog entries triaged

- Chapter 1 plank recipe removal now targets only vanilla-namespace shaped crafting. A broad output-only selector is rejected by the Meta-Chain static audit. Inspection of third-party recipes/datapacks remains open.
- Chapter 1 five-worker food/upkeep design is documented in `CHAPTER1_WORKER_FOOD_LOOP.md`. It uses Villager Workers/Recruits native Crop Farm and Storage Area upkeep; it adds no KubeJS worker AI. Exact installed mod versions, consumption rates, food-strike/resume behaviour and five-worker throughput remain unverified.
- Chapter 2 water-wheel/agriculture baseline is documented in `CHAPTER2_AGRICULTURE_BASELINE.md`. Nine canonical quest item tasks, generated Chapter 2 SNBT tasks and the changed Plough objective localization are synchronized. Meta-Chain statically checks source/generated/localization parity.
- The 25 original unchecked acceptance entries were reviewed. Runtime-, JAR-, FTB Quests Edit Mode-, multiplayer-, schematic- and target-host-dependent entries remain unchecked. Do not close them using source edits or CI status.


## Backlog batch 26–50 — implementation record

The implementation choices, public compatibility sources, changed files and acceptance limits are recorded in `BATCH_26_50_EXECUTION_LOG.md`.

Source-level changes in this batch:
- Added explicit Meta-Chain `cargo check --all-targets` to Full Static Audit.
- Added disposable Meta-Chain generation review CI. It captures generated diffs and changed-tree content from an ephemeral checkout; it does not modify the PR.
- Added Windows x64 and Linux x64 release cdylib builds and symbol/architecture checks. The Windows job is still the relevant acceptance gate until it passes.
- Aligned 20 Chapter 4–6 quest item/count requirements with their named Create/freight/book milestones and added a Rust source/generated/localization parity contract.
- Corrected the optional Tom's Storage terminal item ID to `toms_storage:storage_terminal` and added a static guard for the current ID and optional-mod check.
- Public availability research was recorded for Radium Re-Reforged, Recipe Essentials and LinearReader; compatibility with the installed pack remains unverified.

Deferrals and runtime boundaries:
- JNI remains **deferred** until Chapter 6 profiling proves a measurable bottleneck, as required by `_RULES.md`. Do not add Java/native/KubeJS bridge code before that evidence and approval.
- The recipe LUT remains a helper and is not wired into live recipe execution.
- CPU/IRQ affinity, Windows timer/GPU tuning, GraalVM/AppCDS flags, LinearReader world conversion, mod compatibility, FTB Quests Edit Mode, Forge recipe reloads, freight stations/chunk boundaries, Edict effects, and manual visual review of generated assets remain open.
- The Steam Engine quest now checks for `create:steam_engine`; an item task cannot certify a Level 9 assembled engine.
- Tom's Storage's corrected source ID is not a substitute for recipe reload against the exact installed 1.20.1 JAR.


## Backlog batch 51–75 — implementation record

See `BATCH_51_75_EXECUTION_LOG.md` for the audit trail.

Completed or added source-level work:
- Expanded the Meta-Chain NBT scanner to distinguish inert template-literal text from executable `${...}` expressions; added multiline ItemStack construction and helper-call fixtures. Added a bounds-checked 10-bit key packer and generated LUT argument validation; this remains an unused helper pending a live KubeJS consumer.
- Refactored the GPU guard for injected/mockable adapter discovery; six Windows PowerShell 5.1 scenarios pass. Extracted Nvidium filename reconciliation into snapshot restore and added five Windows rollback scenarios covering active/pre-disabled/both/collision/untracked states plus previous branch/SHA metadata.
- Fixed the Chapter 6 Storage Charter / Item Vault cycle; aligned Precision Mechanism optional-terminal and cake buffer/delivery quests across canonical Markdown, generated SNBT and localization. The 24-entry Rust task contract checks the updated Chapter 4–6 records and Charter-first dependency.
- Added `CHAPTER6_CAKE_AND_STORAGE_INTEGRATION.md` and `CHAPTER7_TRAIN_WAKE_SLEEP_DESIGN.md`. These are design/acceptance docs, not runtime sign-off.
- Expanded the offline validator to mask JavaScript comments, strings and template raw text while scanning executable interpolation; added SNBT bracket, JS false-positive/positive and forbidden-filename fixtures. Full Static Audit still needs to pass before marking this gate complete.

Still open:
- Manual inspection of the disposable Meta-Chain generated-diff artifact and proof of the LUT contract with a live KubeJS/Create consumer.
- Runtime-discovered project-specific NBT helper API fixtures, exact mod JAR compatibility and all Forge/FTB Quests/chunk/train/cake/terminal tests.
- Chapter 7 circuit prototype, wake timing, two-train gridlock and MSPT benchmark.
- Full sync deployment/failure-injection/launcher UX and physical-GPU validation remain open; the Nvidium snapshot restore helper and isolated rollback tests are implemented.
- Host MSPT/1% lows/GC/VRAM and other hardware/JVM benchmarks remain unrun.


## Batch 51–75 follow-up — source review after checklist execution

- FTB Chunks starting-area geometry was corrected: radius 32 meant a 5×5 chunk square, not 2×2. The fresh-world script now issues four radius-0 claims at the centers of chunks (0,0), (1,0), (0,1), and (1,1); per-chunk flags retry missing claims and existing legacy claims are not deleted. See `FTB_CHUNKS_STARTING_CLAIM.md`.
- Static Meta-Chain coverage checks the four anchors, radius-0 command, absence of the old radius-32 invocation, and non-destructive legacy warning. Fresh-world Forge validation remains open.
- Important team caveat: claim ownership is shared through FTB Teams while completion flags are player-persistent. A second party member may encounter already-claimed results; multiplayer semantics have not been accepted.
- The latest compact generation artifact has been structurally inspected: 14 SNBT previews balanced, 710 unique ID occurrences, nine valid palette/coordinate NBT templates with no entity or block-entity payloads, and 25 consistent 16×16 icons. The schematic files remain marker/scaffold layouts, not operational Create contraptions; full semantic/FTB Quests Edit Mode and live LUT-consumer review remain open.
- Offline-validator fixture tests were extended; the latest CI caught and fixed a Rust format-string issue in the mismatched-bracket test message. Only mark the validator acceptance item complete after the latest Full Static Audit succeeds.


## Backlog batch 76–100 — source-level hardening and validation

The implementation and evidence are recorded in `BATCH_76_100_EXECUTION_LOG.md`. This batch does **not** close the remaining live Forge, installed-mod, FTB Quests Edit Mode, Schematicannon, multiplayer, train-circuit or target-host tasks.

- [x] Replace the schematic footprint byte-pattern scan with a bounded, structural NBT parser. Validate Minecraft 1.20.1 DataVersion, dimensions, palette Name/Properties, block positions, state indexes, duplicate coordinates, entities and block-entity payload types.
- [x] Add six NBT regression fixtures: valid structure, duplicate positions, out-of-bounds position, invalid palette index, wrong DataVersion and embedded entity.
- [x] Run the generated-assets audit after `--generate` on the disposable checkout. This ensures the nine ephemeral NBT files are parsed by the actual Rust audit rather than leaving the regular source checkout's absent generated files as a zero-file scan.
- [x] Correct the offline validator's newline-separated tick-hook fixture so the test contains an actual newline rather than the two literal characters `\\n`.
- [x] Verify all static CI jobs on the current implementation/workflow head: Full Static Audit, Meta-Chain Rust QA, disposable generation + generated-file audit, Windows PowerShell 5.1 tooling tests, sync EXE build, Linux/Windows x64 native-kernel build/export checks, Semgrep and CodeQL for Rust, JavaScript/TypeScript and Actions all passed.

Runtime-only gates remain open: verify exact installed mod JAR versions, Forge/KubeJS recipe reloads, FTB Quests Edit Mode, Schematicannon printing and actual Create block-entity/redstone behavior, FTB Chunks multiplayer claims, freight/train commissioning and host performance/backup recovery.


- [x] Replace direct ZIP extraction in Smart Sync with a path-validated, bounded extractor; Windows PowerShell 5.1 CI passes nine isolated archive cases for traversal, absolute/drive paths, backslashes, reserved names, invalid characters, case collisions, symlinks and repository-root shape. See `SMART_SYNC_ARCHIVE_SECURITY.md`.

## Smart Sync discovery follow-up

- Added deterministic Windows PowerShell 5.1 tests proving a unique top-ranked instance is auto-selected, equal-ranked instances invoke the picker and honor the selected path, and picker cancellation does not persist instance state.
- The picker is mocked for CI; native WinForms rendering/navigation and real GitHub token authentication remain interactive acceptance tasks.
- Detailed test contract: `SMART_SYNC_DISCOVERY_TESTS.md`.


## Batch 51–75 implementation note — 2026-12-04

- Meta-Chain NBT audit now distinguishes executable template interpolation from template text and has additional multiline NBT regression fixtures.
- Chapter 7 test model includes exclusive single-track block reservation, but the multi-block scheduler and physical Forge circuit remain open.
- Windows ZIP deployment fixtures now emit standard forward-slash archive names; Windows Tooling Tests passed on commit `387a17a0a50315e0c0c9bc5c548e9f90e015bc51`.
- The Meta-Chain release-preflight unit test was changed to avoid a `Debug` trait requirement on `LocalMod`. Latest-head Rust QA and full audit must be green before static verification is closed.
- Detailed change and acceptance record: `BATCH_51_75_EXECUTION_LOG.md`.


## Current verification checkpoint — 2026-12-04

- Verified implementation head: `e29da4ba5684640a85276d27e78def7098f890b9` (all seven PR workflows passed).
- GitHub Actions completed successfully on that head: Full Static Audit, Meta-Chain Rust QA, Windows Tooling Tests, Build Bureaucracy Sync EXE, Native Kernel Release Build, Meta-Chain Disposable Generation Review, and Security and Code Review.
- Release staging was not performed: the repository has no verified, non-empty installed `mods/` inventory. The release packager intentionally fails closed without one.
- Earlier checkpoint (2026-12-04, before the runtime-evidence status refresh): 279 checked / 83 unchecked items (77.1%). This is retained as historical context, not the current count.

## Current repository audit — 2026-12-04

- Audited implementation baseline on `main`: `9ce25967e9c4238f95c3c6c330dbdc7ffac0613b`; subsequent commits in this audit pass are status-documentation-only. No open pull requests were present at audit time.
- Current checklist count: 275 checked / 80 unchecked (355 total; 77.5%), counted from this file's top-level and nested checklist lines. Checked items remain source/documentation completion only, not runtime acceptance.
- Full Static Audit run `47322417037` and Security and Code Review run `47322417234` passed on the current main commit.
- Highest-priority remaining work: (1) capture actual client/server mod inventories and Forge-selected Jar-in-Jar archives; (2) validate dependency range semantics using Forge-grounded evidence; (3) run clean Forge recipe reload and FTB Quests Edit Mode acceptance; (4) commission Smart Halt and schematic structures in-game; (5) execute chapter progression, worker, train, multiplayer and host-performance acceptance.
- Hard blockers: actual launcher/JAR inventory and a Forge 1.20.1 / 47.3.0 runtime are not present in this repository context. Do not fabricate inventory, API signatures, runtime results, or release identifiers.


## Review-hardening batch — 2026-12-04

- Fixed the Windows audit path-owner comparison so the syntax-reference and manifest-loader exemptions use `Path` equality rather than rendered separators.
- Migrated the legacy `bureaucracy_started` starter-kit completion flag before granting the new starter kit; regression checks guard against duplicate delivery to returning players.
- Corrected Modrinth `/version_files` parsing to consume its documented hash-keyed JSON object response; added successful-object, empty-object, and invalid-array regression tests.
- Made post-sync `latest.log` read errors a non-fatal warning and added a mocked Windows PowerShell regression scenario.
- Isolated PR and main sync-EXE workflow concurrency; corrected audit-verifier wording and synchronized the reusable validation gate with pinned CI tooling.
- All seven validation workflows passed on implementation head `e29da4ba5684640a85276d27e78def7098f890b9`. Forge runtime acceptance, exact installed mod inventory, package import, and host benchmarks remain separate and open.


## Runtime evidence pipeline — 2026-12-04

- [x] Add and validate the read-only Forge 1.20.1 / 47.3.0 runtime inventory collector. Synthetic JAR/log tests pass in Ubuntu CI; the shared PowerShell runner and `audit_all.ps1` parse pass in Windows PowerShell 5.1 CI; CodeQL Python, Actions, JavaScript/TypeScript, Rust, Semgrep, and the full static audit pass. It records JAR SHA-256, mod IDs/versions, Forge manifest substitutions, and loader/dependency ranges. No live game acceptance is implied.

## Post-merge verification — 2026-12-04

- Main merge commit: `ed52356092d790f651e5afdc500d89e6fb8ea05f`.
- Four push workflows passed on that main commit: Full Static Audit, Meta-Chain Rust QA, Build Bureaucracy Sync EXE, and Security and Code Review.
- The seven PR workflows on pre-merge implementation head `e29da4ba5684640a85276d27e78def7098f890b9` remain historical evidence for the full pre-merge test matrix. Do not conflate those two commits.


## Runtime direct-JAR dependency inventory — 2026-12-04

- [x] Implement and CI-validate side-aware dependency checks over direct/top-level JARs: required dependencies must exist for the selected physical side, missing optional dependencies are recorded without blocking, malformed dependency declarations and unresolved loader metadata fail closed, and Maven version ranges are preserved rather than reimplemented. The report writer uses unique atomic temp files; Forge version-token resolution is restricted to the main manifest section. Implementation code head `f4256c93283fe0253a13b063b33c96e6091972d0` passed Full Static Audit (`47319475197`), Windows Tooling Tests (`47319475225`), and Security and Code Review (`47319475237`). The JSON now also exposes machine-readable `dependency_assessment` scope values. This is not full Jar-in-Jar/transitive dependency closure.
- [x] Add bounded recursive inspection of declared Forge Jar-in-Jar metadata in memory. Enforce archive-size, embedded-entry, ZIP-entry-count, embedded-archive-count, depth, cumulative decompression, safe-path, duplicate-path and repeated-hash limits. Synthetic fixtures cover nested mods, libraries without `mods.toml`, traversal, duplicate ZIP entries, malformed JSON, oversized embedded entries, repeated hashes, archive-count/depth caps and cumulative decompression limits. Embedded candidates are not counted as confirmed loaded mods. Forge Jar-in-Jar selection and mod dependency version ranges remain unevaluated; resolver compatibility is not claimed.
- [ ] Validate declared dependency version ranges against Forge's actual resolver semantics or captured loader-resolved runtime data. Do not implement a partial Maven parser and claim compatibility.


## DEVKIT engineering workflow review — 2026-12-04

- Used the read-only `tanushgargjanuary-bot/Agent-Universal-Devkit` guidance as process input: Mini-PRP planning, scientific debugging, triple-pass contract/edge-case/privacy review, and the universal + software-engineering + game/simulation rubrics. DEVKIT's current resource registry did not contain this modpack and its native knowledge entries were drafts; no unreviewed code, dependency, or API guidance was imported. Target-repository policy and Forge-version evidence remained authoritative.


## PR #2 merge and post-merge validation — 2026-12-04

- PR #2 (`Add fail-closed Forge runtime evidence pipeline`) was squash-merged into `main` at `d162af5386e91fd33527f0e44f23b4e5c0880eda`.
- Final PR head `900d6a2842069bae044f25ca3ff0afb6b2cb7ba2`: Full Static Audit run `47320149131`, Windows Tooling Tests run `47320149240`, and Security and Code Review run `47320149177` all passed.
- Post-merge `main` commit `d162af5`: Full Static Audit run `47320837685` and Security and Code Review run `47320837748` both passed.
- Windows Tooling Tests is PR-triggered; its successful final-head run is recorded above. No real Forge inventory, gameplay test, FTB Quests Edit Mode review, schematic commissioning, multiplayer test, release import, or host benchmark was run.

# Create: Bureaucracy (Minecraft Modpack)

> **Agent entry point:** Start with [AGENT_HANDOFF.md](AGENT_HANDOFF.md), then read [`_RULES.md`](_RULES.md), [`COHESION_MATRIX.md`](COHESION_MATRIX.md), and [`WIP.md`](WIP.md). The handoff records the current repository snapshot, verified checks, unresolved runtime work, and recommended next steps.
>
> **Status discipline:** Source implementation, static validation, runtime acceptance, and release readiness are separate states. A passing CI run or generated artifact does not prove behavior in Minecraft. `COHESION_MATRIX.md` and the current summary at the top of `WIP.md` are the status authorities; `_AI_SYNC.md` is historical.
>
> **Resume procedure:** Use [`COHESION_PROCESS_PROMPT.md`](COHESION_PROCESS_PROMPT.md) for a repository-wide audit. Preserve the source-of-truth hierarchy: platform/API reference → `_RULES.md` → `MASTER_SPEC_V1.md` → canonical data → implementation/generated outputs → cohesion matrix/WIP → README → historical log. Never invent APIs or silently mark runtime work complete.

## 1. Core Philosophy: The Economic Barrier
Players can physically mine and build for decoration, but manual labor is not intended to bypass progression. KubeJS gates selected progression-critical vanilla recipes, while the complete recipe/bypass audit across installed mods and datapacks remains open. The design requires raw materials to enter Create machinery or Villager Workers production chains; not every chapter's processing chain is implemented or runtime-verified yet.

### Chapter 1 Recipe Baseline

Chapter 1's raw iron/copper crushing and washing stages are supplied by Create's built-in recipes; `chapter1_2_gates.js` removes only vanilla furnace smelting/blasting bypasses. The wheat-to-flour stage uses Create's built-in Millstone recipe. The Bureaucracy manifest owns flour washing and dough smoking. The smoking handler uses KubeJS 1.20.1's `event.smoking(result, ingredient)` method, not a Create-addon smoking method.

The expected upstream Create 6.0.8 recipe inputs, outputs, wood-family coverage, version caveat and source links are documented in [`CHAPTER1_CREATE_RECIPE_BASELINE.md`](CHAPTER1_CREATE_RECIPE_BASELINE.md). This reference is not proof that the local installation contains Create 6.0.8; exact installed mod versions and clean-server reload still require runtime validation.

## 2. Hardcoded System Mechanics & Failsafes

BANNED MOD: MineColonies. STRICT REQUIREMENT: Villager Workers. The food-strike AI is native to the Villager Workers mod and must not be scripted via KubeJS.
* **Starter Kit:** The first-login onboarding path grants 1 FTB Quests book, 1 Create Wrench, 2 Emeralds, and 16 Bread. Delivery is guarded by the `bureaucracy_starter_given` persistent flag; fresh-world delivery, repeat-login idempotency, and inventory-full handling still require Forge runtime validation.
* **Battery Mode:** The design relies on Villager Workers' native food-strike AI: workers should strike ("Zzz") and factories should halt until food is restored. Verify this behavior in the exact installed mod build; do not reimplement it in KubeJS.
* **Smart Halt (No Spills) design standard:** Factory blueprints are intended to use a Stockpile Switch (95% stop / 75% resume) wired to a Clutch, plus a Display Board showing "!! OUTPUT FULL !!". Current NBT files are structural templates; the working block-entity filters and redstone wiring still require in-game setup and validation.
* **Chunk Grid:** Blueprints are strict 16x16 or 32x32 grids to align with FTB Chunks force-loading.

## 3. The 9-Chapter Arc (Design Goals; See Cohesion Matrix for Current Status)
1. **Outpost:** 5 villagers, Hand-cranks, basic wood/stone.
2. **Hamlet:** Water wheels, agriculture. Unlocks Schematicannon.
3. **Town:** Automate paper/minting for "City Coins". Unlocks Brass.
4. **Factory District:** Belts, mechanical arms, Steam Engines.
5. **Railway Boom:** Starter ores deplete. Create Trains unlock.
6. **Bureaucracy:** Luxury goods, logistics, and storage-charter progression. An optional Tom's Simple Storage terminal gate exists; full digital-storage integration remains unfinished.
7. **Metropolis:** Multi-train gridlock management.
8. **Megalopolis:** Chunk-sized blueprints.
9. **Capital:** Massive solid-fuel lines to the final monument for rotational overload.


Current cross-file status and canonical ownership: see [`COHESION_MATRIX.md`](COHESION_MATRIX.md). The repeatable audit procedure is [`COHESION_PROCESS_PROMPT.md`](COHESION_PROCESS_PROMPT.md), and the latest findings are in [`COHESION_AUDIT_REPORT.md`](COHESION_AUDIT_REPORT.md).

## Hardware & GPU Compatibility

The pack's baseline rendering stack must remain hardware-agnostic. Nvidium is optional and client-only. If using Intel or AMD integrated graphics, or any system without a supported NVIDIA adapter, remove `mods/nvidium*.jar` before first launch. No gameplay script or required configuration depends on Nvidium.


## Runtime Environment Evidence

A static audit cannot identify which Forge build and mod JARs are installed in a launcher instance. After launching the target Forge 1.20.1 / 47.3.0 instance at least once, capture its runtime fingerprint and JAR provenance with Python 3.11+:

~~~powershell
python tools/runtime_inventory.py --instance-dir "D:\Games\CurseForge\Instances\Create Bureaucracy" --side client --output runtime-evidence.json
~~~

For a dedicated server instance, pass `--side server`. The collector records SHA-256 provenance and Forge mod metadata for top-level JARs, then recursively inspects explicitly declared Jar-in-Jar archives in memory under strict size/depth/count/decompression limits. Embedded mod metadata is recorded separately as unresolved candidates; it is not treated as loaded or as satisfying a dependency. Declared version ranges are preserved but not evaluated with Forge's resolver. The collector fails closed on missing/ambiguous metadata, invalid or duplicate top-level IDs, unresolved placeholders, missing mandatory top-level dependencies, or a runtime other than Minecraft 1.20.1 / Forge 47.3.0. It does not establish actual JarSelector selection, full transitive closure, or gameplay acceptance; see the evidence guide.

The collector does not launch or modify Minecraft and does not claim recipe, quest, worker, multiplayer, schematic, performance, or package-import acceptance. See [RUNTIME_EVIDENCE_PIPELINE.md](RUNTIME_EVIDENCE_PIPELINE.md) for the evidence schema and limits. Do not publish a local inventory unless you intend to share the installed mod list.

## Release Packaging — v1.0.0-rc2

From the repository root, run:

```sh
cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --release
```

To scan a launcher instance's installed mod JARs, pass its mods directory:

```sh
cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --release --mods-dir "D:\\Games\\CurseForge\\Instances\\Create Bureaucracy\\mods"
```

If `--mods-dir` is omitted, the packager scans `./mods` (or the repository's `mods/` directory if present). **Release staging fails closed before generation** when no installed mods directory is found, the path is invalid, or the directory contains no `.jar` files; it will not stage a release from an absent or empty installed-mod inventory or modify generated outputs for an invalid release request. Every discovered JAR is SHA-1/SHA-512 hashed. One batched Modrinth SHA-512 lookup resolves recognized files into `dist/modrinth/modrinth.index.json`; unmatched JARs are copied into `dist/modrinth/overrides/mods/` and logged. Modrinth-supplied and local-fallback filenames are checked as safe cross-platform `.jar` basenames and duplicate names are rejected; release-tree copying refuses symlinks and staged-package activation restores the previous package on rename failure. See `RELEASE_PACKAGE_FILENAME_SAFETY.md`.

The packager stages:
- `dist/curseforge/` with `manifest.json` and `overrides/`.
- `dist/modrinth/` with `modrinth.index.json` and `overrides/`.
- `dist/Create-Bureaucracy-release/` for the generic source package.

The exports target Minecraft 1.20.1 / Forge 47.3.0 and include `config/`, `kubejs/`, `resourcepacks/`, and generated `schematics/`. **CurseForge still requires verified CurseForge projectID/fileID pairs**; Modrinth hashes cannot be converted into those identifiers, so its manifest file list remains empty until those IDs are supplied. Do not upload that CurseForge export as a complete modpack yet.

## Automated Setup & Structural Layout Templates

The pack ships Flywheel, FPS Reducer, ImmediatelyFast and Embeddium config defaults. Exact option-key compatibility still depends on the installed mod versions and must be checked in the target client.

First-world setup applies `spawnRadius 4` only. Chunky pre-generation is never automatic: an operator must run `/bureaucracy_bench pregen`, which checks `Platform.isLoaded('chunky')` before starting a circle centered at 0,0 with a 1000-block radius (approximately 12,300 chunks). This is still a substantial one-time disk/CPU workload; monitor disk space and server performance.

On first login, the onboarding script requests four extra claim slots and four extra force-load slots, then issues four FTB Chunks `claim_as <team/player-name> 0 <x> <z>` calls at X/Z column anchors `(8,8)`, `(24,8)`, `(8,24)`, and `(24,24)`. In the 1.20.1-era command source, the radius is in blocks and is shifted right by four before an inclusive square loop; radius 32 therefore means 5x5 (25 chunks), while radius 0 at each explicit anchor claims one chunk. Per-chunk flags preserve successful claims and retry only missing ones. Existing worlds with the previous completion flag are warned to inspect the legacy claim; the script does not unclaim potentially legitimate territory. The exact command semantics and resulting 2x2 footprint still require in-game verification on the installed FTB Chunks build. See `FTB_CHUNKS_STARTING_CLAIM.md` for the command/source review and runtime checklist.

Meta-Chain generates missing 16x16 RGBA item icons for registered custom items under `kubejs/assets/kubejs/textures/item/`, preserving any manually supplied texture. The icon generator uses deterministic tier colors and item silhouettes. Meta-Chain generates nine gzip-compressed Minecraft 1.20.1 structure-format NBT files under `schematics/`. These are **16x16 / 32x32 Structural Layout Templates**: standard block-palette structures marking factory footprints and machine placement. `schematics/BLUEPRINT_MANIFEST.md` indexes manifest recipes marked for schematic support and records per-block counts for the nine templates. They are not per-recipe physical Create contraptions or pre-configured/certified Create contraptions. After printing, builders must configure and test the Stockpile Switch at 95% stop / 75% resume, pair the Display Link with the intended Display Board, and verify clutch wiring and machine behavior. The NBT templates do not encode those block-entity settings or working redstone connections.

**RAM allocation remains a launcher setting.** Choose 4GB–10GB according to the host's actual RAM budget; do not allocate the full physical RAM to Minecraft. Cross-launcher heap allocation cannot be reliably configured by pack files. An optional Java 21 Generational ZGC argument profile is provided in `config/jvm_args_java21.txt`; import its four flags through the launcher only when running Java 21. ZGC is a low-latency collector, not a zero-pause guarantee, and `AlwaysPreTouch` can increase startup time and committed memory.

## One-Click Windows Sync

Download **[BureaucracySync.exe](https://github.com/tanushgargjanuary-bot/Create-Bureaucracy-Minecraft-Modpack-/releases/tag/sync-latest)** from the latest sync release and double-click it. No repository checkout, PowerShell command, execution-policy change, Git, curl, or 7-Zip is required.

The executable embeds the PowerShell sync engine and runs it using Windows PowerShell 5.1, which is built into supported Windows installations. It automatically:

1. Finds the Minecraft instance using saved state and common launcher locations; opens a folder picker only when the correct instance cannot be identified.
2. Checks the GitHub branch SHA and skips downloads when already current.
3. Creates a timestamped ZIP backup of `saves/` under `backups/` (retains the 10 newest). The archive is written to a temporary file and published only after ZIP creation succeeds. A running Java process triggers a warning: close Minecraft/server before relying on the backup as a consistent recovery point. A rollback snapshot of deployed roots is also created.
4. Extracts the GitHub ZIP in a temporary directory with per-entry path validation (traversal, absolute/drive paths, reserved names, case collisions and symlinks are rejected; extraction is bounded to 512 MiB per file / 1 GiB total). It then updates only `config/`, `kubejs/`, `resourcepacks/`, and `schematics/`; config is overlaid without mirroring/deleting mod-generated files. It does not replace mods, saves, options, or server lists.
5. Audits SNBT/KubeJS integrity, applies the Nvidium compatibility guard, scans `logs/latest.log` for common script/quest errors, and copies `/reload` if Minecraft is running.

The executable stores its extracted script and sync state under `%LOCALAPPDATA%\CreateBureaucracy\SyncRuntime\`. Rollback snapshots remain inside the selected Minecraft instance under `.bureaucracy_rollback\`.

Optional command-line switches (for advanced use):

```text
BureaucracySync.exe -Force
BureaucracySync.exe -Rollback
BureaucracySync.exe -InstanceDir "D:\Games\MyInstance"
BureaucracySync.exe -Branch "release-candidate"
```

The Windows build workflow parses the sync engine with Windows PowerShell 5.1, runs PSScriptAnalyzer 1.25.0, compiles the executable on pull requests, and republishes the latest prerelease on main-branch changes to the sync engine or launcher. `.github/workflows/windows-tooling-tests.yml` runs GPU-guard and sync-engine lifecycle tests on Windows PowerShell 5.1. The tests cover mocked NVIDIA/Intel/AMD detection, query failure, saved instance path, supported launcher-root paths, same-SHA/`-Force` decisions, successful deployment, injected copy-failure rollback, offline manual rollback, three-snapshot pruning, and restoration of absent-before-sync directories. This is deterministic engine coverage; the interactive FolderBrowserDialog, real public/private GitHub authentication, compiled EXE end-user flow, and Windows 10/11 player-machine tests remain separate acceptance items.

## Data-Driven Compiler Pipeline — v1.0.0 implementation milestone

config/bureaucracy/recipes_manifest.json is the canonical manifest for custom Create processing recipes. kubejs/server_scripts/manifest_loader.js registers its entries; the chapter scripts retain vanilla recipe removals and crafting/progression gates to avoid duplicate Create recipe registration. Sequenced Assembly entries use optional sequence and transitional_item fields in addition to the base manifest schema. The Brass Permit is both a mixing input and an output so the catalyst is returned.

config/bureaucracy/Quests.md contains 227 canonical quests: 198 chapter quests (22 per chapter), 15 Governance/recovery quests, and 14 Corporate Hierarchy quests. tools/meta_chain/src/quest_compiler.rs parses permanent @slug identifiers, derives quest/task/multi-reward/command IDs with 64-bit FNV-1a, validates references and item namespace prefixes, checks the dependency DAG, lays out nodes, and writes the nine chapter SNBT files plus Governance, Corporate Hierarchy, and localization entries. Run `cargo run --release --manifest-path tools/meta_chain/Cargo.toml -- --generate` to regenerate the quest and schematic outputs. `--audit` is read-only: it checks the committed generated artifacts and must not be used as a generation command. Existing quest IDs are replaced by slug-derived IDs on generation. Never regenerate quest data directly into an established save without a full world backup and a verified migration; follow `FTB_QUEST_ID_MIGRATION.md`. Deterministic source-ID tests do not prove saved-world progress migration.

The quest outline parser fails closed on malformed permanent slugs, unsupported chapter numbers, invalid item IDs/counts, duplicate fields/dependencies, missing or cyclic prerequisites, malformed command rewards, and elevated-permission flags without commands. Boolean flags accept explicit true/false values. The compiler also renders repeatable item tasks with `consume_items: false` and one-shot tasks with `consume_items: true`. Regression tests cover these parser and rendering contracts; they do not replace FTB Quests Edit Mode or live reward testing.

**Not yet a v1.0.0 runtime sign-off:** the manifest recipe serializers need a clean Forge/KubeJS reload test. The current NBT schematic generator has not yet been upgraded to encode verified Create BlockEntity filter/threshold data, and the requested verify_all in-game placement/physics harness is not implemented. The Meta-Chain compiles all 227 canonical quests; the static audit checks generated quest counts, IDs, groups, and localization. Earlier Full Static Audit, Meta-Chain QA, and Windows sync builds passed on prior cohesion snapshots; those historical results do not validate the current branch head. Current PR checks must be read from the live pull-request status. These are static/build checks, not Forge runtime acceptance. FTB Quests Edit Mode acceptance and in-game quest/reward validation remain pending. Do not describe the existing .nbt assets as working Create contraptions until those checks pass.

- Meta-Chain recipe LUT reads the JSON manifest and supports at most three distinct inputs. Recipes with more than three inputs are explicitly skipped by that helper; the full KubeJS manifest loader remains authoritative. Returned catalysts already listed as sequence ingredients are not appended a second time by the LUT builder. The Sovereign CEO assembly declares Provincial Tribute, Sovereign CEO Decree, and City Coin as its base inputs; the Decree remains a returned catalyst.

## Corporate Management Hierarchy

The Corporate Hierarchy chapter adds seven promotion rungs from Solo Founder through Sovereign CEO, with seven repeatable paper-based lost-promotion reissues. It is a separate FTB Quests chapter in Group 2, uses deterministic FNV-1a 64-bit quest/task/reward IDs, and adds no NPCs or pathfinding entities. Promotion items and Provincial Tribute are stateless KubeJS items.

Five management recipes are centralized in recipes_manifest.json: Crew Boss and Department Manager ration delegation, Regional Governor provincial imports, VP Council tribute conversion, and Sovereign CEO fuel-pallet assembly. Catalyst items are returned as recipe outputs to preserve them. Ration unpacking is implemented as Create Mixing rather than Cutting/Pressing because the multi-input badge-return operation must preserve the promotion credential. Provincial imports require the Regional Governor Commission as a returned catalyst; Plant Director authority is represented by its separate Precision Mechanism and Smart Halt quest gate.

## Master Specification & Static Audit — v1.0.0 implementation milestone

`MASTER_SPEC_V1.md` consolidates the runtime, progression, quest, and static-audit requirements. Adaptive memory now waits for client options; first-world startup no longer launches Chunky; pre-generation is operator-triggered through `/bureaucracy_bench pregen`. Industrial input and Villager Worker food guidance are exposed through tooltips and non-blocking furnace hints.

The canonical quest source now includes the seven-rung corporate branch, all promotion reissues, missing permit recovery paths, and the repeatable emergency starter bailout. The quest compiler emits FNV-1a chapter, governance, and corporate SNBT; the static audit checks manifest schema and catalyst returns/recovery, custom-item registry/localization/tooltip parity, all active-script item references, single-owner Create recipe registration, canonical-to-generated quest counts/groups/title keys, dependency IDs, banned tick-polling/pathfinding/sweeper patterns, and structural SNBT ID uniqueness.

The full static audit pipeline is `tools/audit_all.ps1` / `.github/workflows/audit.yml` (Meta-Chain format/check/Clippy/tests and read-only audit; offline-validator and native-kernel formatting/tests; offline repository validation; pinned Biome 2.6.10; Taplo). The audit runs an explicit `cargo check --all-targets` for Meta-Chain. `.github/workflows/security-review.yml` additionally runs GitHub CodeQL for JavaScript/TypeScript, Rust and GitHub Actions, plus Semgrep Community Edition 1.188.0 with a SARIF artifact. Semgrep is configured with `--error`, so findings fail the security job. Treat scanner findings as review input requiring triage; neither static scanning nor CI establishes Forge runtime acceptance.

`.github/workflows/meta-chain-qa.yml` compiles Meta-Chain, runs formatting and unit tests, and only stages release layouts when an actual `mods/*.jar` inventory is present; it skips release artifacts when the inventory is absent. `.github/workflows/meta-chain-copy-review.yml` runs generation on a clean disposable checkout, then runs the read-only Meta-Chain `--audit` on that same generated tree before uploading the diff/artifact. This post-generation audit validates generated NBT files that are intentionally not committed in the source tree. The bounded NBT parser checks Minecraft 1.20.1 DataVersion, dimensions, palette names/properties, state indexes, unique in-bounds block coordinates, entity lists and block-entity payload types. The workflow never modifies or commits generated output. `.github/workflows/native-kernel-release.yml` builds and inspects the Rust cdylib for Windows x64 and Linux x64, including architecture and exported `solve_supply_grid` checks; this is not a JNI integration. `.github/workflows/windows-tooling-tests.yml` runs the GPU guard's mocked NVIDIA, Intel, AMD, CIM-failure, backup-collision and missing-mods scenarios plus isolated sync-snapshot restoration tests for active/pre-disabled Nvidium filenames, original-both-state preservation, collision safety, unrelated optional jars, and branch/SHA rollback metadata under Windows PowerShell 5.1. The Meta-Chain audit checks canonical quest/recipe counts, starter-kit documentation parity, generated quest paths, management authority wording, final TODO markers on active gameplay scripts, nine Chapter 2 agriculture task artifacts, 24 Chapter 4–6 milestone task artifacts (including the Chapter 6 Charter-first dependency and cake tasks), and the optional Tom's Storage terminal registry ID. Runtime acceptance is still separate: Create recipes, FTB Quests command rewards, schematic physics, freight/rail behavior, optional storage integrations, and FancyMenu layout require validation in the exact Forge 1.20.1 mod build.

The offline validator now masks JavaScript comments, quoted strings and template-literal raw text before checking banned per-tick hooks, while still inspecting executable `${...}` interpolation. Its tests cover multiline ItemStack/NBT construction, whitespace-separated tick hooks, inert text, malformed SNBT brackets, and the forbidden `entity_sweeper.js` filename. The disposable generation workflow also runs `node --check` on the generated integer recipe LUT before producing its compact review artifact. That artifact includes small PNG and structural NBT outputs, Cargo lockfiles, text diffs and minified SNBT previews; large binary outputs are inventoried rather than duplicated into a large ZIP. Manual review of those generated assets remains a distinct acceptance step.

The Meta-Chain static audit also enforces 18 late-chapter and management recipe contracts: Chapter 4 processing, Chapter 5 track assembly, Chapter 6 freight/book recipes, Chapter 7 alloy pallets, Chapter 8 fuel pallets, Chapter 9 Monument Core sequencing, and credential-return behavior for the five management recipes. It also locks the seven Corporate Hierarchy promotion prerequisites, canonical City Coin costs, required rewards, Regional Governor permission reward, and seven repeatable credential reissues. These checks protect source consistency only; they do not certify the corresponding Create recipes, FTB Quests, or FTB Chunks behavior in-game. The canonical rung coin costs are 500, 2,500, 15,000, and 50,000 City Coins; currency acquisition rate and balance still need playtesting.

The master request for global item-drop deletion is intentionally not implemented because `_RULES.md` prohibits aggressive global item despawn. The requested 16x6x10 schematic size also conflicts with the repository's mandatory chunk-aligned 16x16 / 32x32 factory grid; the latter remains authoritative. Verified CurseForge project/file IDs and a shipped mod-JAR inventory are not available in this source repository, so a complete mod lockfile is not fabricated. Release staging requires an installed mods directory containing at least one JAR and refuses to emit empty dependency manifests.


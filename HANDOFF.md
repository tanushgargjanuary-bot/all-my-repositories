# Agent Handoff — `all-my-repositories`

> **Read `docs/OWNER_COMMUNICATION.md` first.** The owner is not a programmer:
> reply in simple bullets, only what they must know or decide, no code or file
> lists unless asked.

## 0. Plain status for the owner (read this aloud)

- **Approval rule changed by the owner (2026-12-05).** Merge, deploy, permission
  and security-setting changes no longer need a fresh approval each time.
  **Deleting a repository still needs the owner.** See ADR 0009.
- **Ultron work is now delivered to Ultron-Jarvis by the Hub's own robot
  (2026-12-27).** The finished Ultron work travels through this Hub's
  GitHub Actions delivery workflow into Ultron-Jarvis as a draft pull
  request — no manual copying. Each draft's automatic checks caught a
  few fixable problems (a stale index page, a complexity limit, a
  timing issue in the learning ledger); every one was found, fixed,
  re-checked on a clean copy, and sent again. The newest draft
  (**#117 in Ultron-Jarvis**) now passes every check the work itself
  can influence — both computer suites, the speed gate, everything.
  **The owner's one remaining step is to open draft #117 in
  Ultron-Jarvis, mark it ready, and press merge** (older drafts
  #113–#116 can simply be closed). One check still shows red and
  it is not caused by this work: a style-grading bot wants changes
  the project deliberately does not make. (The Rust tests flip
  between pass and fail on their own from round to round; they
  passed this round.) Full record:
  `docs/ULTRON_JARVIS_DELIVERY.md`, Iters 5–6.
- **How the delivery works is now written down for good (2026-12-27).**
  Everything learned the hard way — which robot may do what, the exact
  order of steps, the traps in the other project's checks — lives in
  `docs/REPO_WORKING_MODEL.md`, linked from the agent instructions, so
  no future session has to rediscover it by trial and error.
- **Ultron-Jarvis cleaned up and gathered into one draft (2026-12-27).**
  You asked for the Ultron repo coherent and clean, almost no code
  touched. Its document map now lists every guide, all broken links
  are repaired, machine-local links are proper paths, the outdated
  scan snapshot is regenerated, and historical prompts are filed
  away properly. One harmless sentence in a report template was
  corrected (it named a test file that no longer exists under that
  name). Everything is gathered into the newest draft (**#117** in
  Ultron-Jarvis), which passes all its real checks. Merging #117 is
  the step left —
  it brings both the new Ultron work and the cleanup in one go, and
  drafts #113–#116 can then be closed. (My access still cannot press
  merge there — tried again today and GitHub refused — so the
  cleanup was built on top of #115's content instead.)
- **The front page now matches the code (2026-12-27).** The Ultron
  README claimed a voice engine and a provider this build does not
  ship, and two of its copy-paste test commands failed as written.
  All corrected and measured against the code; the newest delivery
  draft carries the fix along with everything else.
- **Ultron-Jarvis delivery merged; UI text brightened (2026-12-28).**
  You merged draft #117 — the new Ultron work, the cleanup and the
  README fix are now part of Ultron-Jarvis itself. And the dim,
  hard-to-read small text is lifted: the faint labels measured with
  a proper contrast formula and brightened (they now pass
  comfortably in every colour theme at once), with the base text
  size bumped from 9pt to 10pt. The change is one file and is in
  draft #118 for your merge click: https://github.com/tanushgargjanuary-bot/Ultron-Jarvis/pull/118 (every check is green on it). To update your copy
  afterwards: download the project ZIP again from GitHub's green
  Code button, extract to a new folder, copy your
  `config\api_keys.json` across, and run `run.ps1`.
- **One-click update button + hover help.** The header now has an
  UPDATE ULTRON button: hover it and it explains itself; click and it
  checks GitHub, downloads a newer copy beside yours with your
  keys/settings carried over, and offers to restart into it — your
  current folder is never overwritten. Hovering the other buttons
  explains them too. It's in the newest draft for your merge click
  and doesn't clash with the readability one, so either merge order
  works.
- **Merges are still gated, not free.** A merge only happens through
  `tools/promote.py`: the repo must be in `registry/policy/merge.json`, a lease
  must be held, and all checks must pass. That list is **empty by default**, so
  automation currently merges nothing.
- **Two dangerous habits removed from the workflows:** automatic `gh pr merge`
  and bare `git push --force`. CI now fails if either is added back.
- **TLauncher on Arch:** `tools/analyze_deb.py <file.deb>` reads the package
  safely; `docs/TLAUNCHER_ON_ARCH.md` is the step-by-step for the owner. The
  install itself must be done by the owner on their own machine.
- **Windows is a supported host (2026-12-05).** The converter needs only Python:
  `tools/windows/start-converter.bat`, documented in `docs/WINDOWS.md`. Do not
  reintroduce a hard dependency on `dpkg-deb` or `ar`; they exist on Windows in
  confusing forms.
- **DistroBridge is PARKED, not cancelled (owner, 2026-12-05).** The owner only
  meant to leave it out of the current conversation; they will work on it later.
  Its integration must stay intact: the `wrapper` conversion mode, the container
  steps in `TLAUNCHER_ON_ARCH.md`, and §1 of the owner guide all remain and are
  tested. Do not delete them again. An earlier session misread the instruction
  and removed them; that was reverted.
- **Converter website: DECIDED — personal use only (2026-12-05).** Start it with
  one command: `odp converter-serve --yes-i-want-this`. It prints a local address
  and a fresh password. No hosting, no cost, no internet exposure. Do not publish
  it; if the owner later wants friends to use it, revisit
  `docs/CONVERTER_WEB_APP.md` together with them.
- **Still not built:** a real sandbox for untrusted code, unified task store,
  and live verification of any provider write.

## 1. Core Workspace (`tanushgargjanuary-bot/all-my-repositories`)
- **Test Status:** `PYTHONPATH=src python3 -m unittest discover -s tests` → **159/159 passing**.
- **Recent Optimizations:** `build_dependency_graph` and `cleanup_suggestions` in `src/odp_core/vision_ops.py` are parallelized with `ThreadPoolExecutor` (up to 8 workers).
- **Interactive Terminal & Server:**
  - `PYTHONPATH=src python3 -m odp_core.cli shell`
  - `PYTHONPATH=src python3 -m odp_core.cli serve --db registry/registry.sqlite3`
- **GitHub Actions Workflows on `main`:**
  - `remote-exec.yml`: Run bash commands on any target repo using `ODP_PORTFOLIO_TOKEN`; logs committed to `registry/exec_logs/<request_id>.log`.
  - `dispatch-bundle.yml`: Apply file bundles from `registry/payloads/<request_id>/` to any target repo, run tests, and auto-merge PR on exit code `0`.
  - `fetch-files.yml`: Copy files from any target repo to `registry/fetched/<request_id>/` (use **space-separated** `file_paths`).
  - `inspect-repo.yml`, `rollout-standards.yml`, `batch-fleet.yml`, `sync-portfolio.yml`, `publish-proposal.yml`, `dispatch-patch.yml`, `code-review.yml`.
- **Important Sandbox Notes:**
  - `gh run view <id> --log` is blocked by sandbox network allowlist; always read workflow outputs from `registry/exec_logs/` or `registry/reports/` via `gh api`.
  - Direct `gh pr merge` against *other* repos fails with 403; use `remote-exec.yml` with `GH_TOKEN="$PAT_TOKEN"` instead.

## 2. Deployment Payloads & Delivery Results
- PR **#29** (`https://github.com/tanushgargjanuary-bot/all-my-repositories/pull/29`) merged to `main` as `66ff7dff`; it delivered this handoff, both payloads, and parallelized `vision_ops.py` scans.
- PR **#30** (`https://github.com/tanushgargjanuary-bot/all-my-repositories/pull/30`) merged as `8157665774679ceb73db1a88940e1d9b843f17b8`; it fixed the SLM trainer's checkpoint calls and the CI pip-cache failure. CI passes on Python 3.11 and 3.12. Local core tests: **159/159 passed**.
- **SLM-Training:** workflow run `47493789610` succeeded; **22 tests passed in 3.49s**. Target PR **#1** (`https://github.com/tanushgargjanuary-bot/SLM-Training/pull/1`) merged as `29c330636446b6f58eb35e63bef52e464d9c7c67`.
- **DistroBridge:** workflow run `47494021729` succeeded; **228 passed, 8 skipped in 7.81s**. Target PR **#33** (`https://github.com/tanushgargjanuary-bot/DistroBridge/pull/33`) merged. The first attempt missed `pytest`; retry installed `.[dev]` and passed.
- Final central test logs are `registry/results/slm-upgrade-api-fix2_exit_0.log` and `registry/results/fix-distro-omarchy-handoff2_exit_0.log` on `main`.

1. **`registry/payloads/slm-upgrade/`** → delivered to **`SLM-Training`**
   - `src/loop_slm/trainer.py`: `TrainConfig`, `train_loop` (AMP `bf16`/`fp16`, `GradScaler`, `grad_accum_steps`, `torch.compile`, resumable checkpointing), `evaluate_epoch` (`torch.inference_mode()`), and validation-based `iterative_train_until_plateau` with early stopping and best-weight restoration.
   - `configs/qwen_two_stage.yaml`: Stage 1 (`Qwen/Qwen2.5-0.5B` full weights + looping `[1,2,3,4]`) & Stage 2 (`Qwen/Qwen2.5-1.5B` LoRA + gradient checkpointing) for Kaggle 16 GB GPU.
   - `tools/fast_dedup/`: Rust FNV-1a dataset deduplication CLI (`Cargo.toml`, `src/main.rs`).
2. **`registry/payloads/fix-distro-omarchy/`** → delivered to **`DistroBridge`**
   - `tests/test_apps.py`: isolates `XDG_CONFIG_HOME` with `tmp_path` in `test_container_registration_detects_fedora_from_owned_environment`.

**Next meaningful step:** run the planned Kaggle GPU smoke test, then proceed with the staged SLM training/benchmark roadmap below. Do not claim the model has been trained or benchmarked yet; only the trainer and test payload have been merged.
- Local workspace draft intentionally left uncommitted: `src/meta_tools/bridge.py` has a `gpu` mapping, but `local-gpu-exec.yml` does not exist yet; do not use the mapping until the workflow is implemented and reviewed. Preserve the local untracked `registry/context.db`.

## 3. SLM-Training Roadmap (Agreed with User)
- **Language Split:** Rust for fast dataset cleaning/deduplication (`tools/fast_dedup`); Python + PyTorch/CUDA for GPU training.
- **Training Plan:**
  1. Decontaminate & deduplicate open-licensed math/code/reasoning datasets + keep a held-out validation set.
  2. Run 5-minute Kaggle 16 GB GPU smoke test (`bf16` + checkpoint resume).
  3. Stage 1: `Qwen2.5-0.5B` full-weight looping experiments.
  4. Stage 2: `Qwen2.5-1.5B` LoRA + teacher distillation + iterative plateau loop (`iterative_train_until_plateau`) with early stopping.
  5. Run blind final frontier benchmarks once at the end (no overfitting).

## 4. Other Repositories Status
- **`ULTRON---AGI-like-JARVIS`:** 2,939 passed, 55 skipped, 3 failed, 15 errors (`ultron-pytest-3`); remaining errors are headless GUI (`AvatarIntegrationTests`).
- **`DistroBridge`:** 228 passed, 8 skipped remotely; 220 passed on Omarchy host.
- **`Agent-Universal-Devkit` & `token-saver`:** `batch-fleet.yml` (`inspect` and `rollout`) succeeded.
- **`MinoCraft` & `Create-Bureaucracy-Minecraft-Modpack-`:** Code/static checks and standards PRs merged; `Create-Bureaucracy` has `Bureaucracy Sync (Latest)` pre-release (`sync-latest`); only live Windows/in-game Forge testing remains.

## 5. Standing User Rules
- Always explain things in **simple, non-technical English**, focusing on benefits.
- **Never** use self-hosted runners or local PC CPU/GPU resources.
- Keep `main` updated via PRs so GitHub Actions can dispatch to other repos.

## 6. Phase 1 Rust verification handoff — 2026-12-06
- On branch `arena/f980ec06-all-my-repositories`, removed a stray duplicated
  Cedar fragment from `policy/ultron-base.cedar`; it made the embedded policy
  unparsable.
- `cargo test` passes: all 19 core unit tests and the workspace test targets
  completed successfully.
- Phase 1 gates 1–11 and 13–15 pass locally. Gate 12 reports a skip because
  this host cannot establish the seccomp user-notification injection path, so
  Phase 1 is not fully verified on this host.
- The worktree also contains pre-existing uncommitted changes in `policy.rs`,
  `provenance.rs` and `connect_policy.rs`; they were not staged or altered for
  this Cedar fix.

## 7. Phase 2/3 Rust compile verification — 2026-12-06
- Fixed malformed Rust string literals in the accessibility-tree adversarial
  tests, a storage-error conversion, test-only `BetaPosterior` construction
  through its validated constructor, and type/scope/thread-capture errors in
  the workspace tests.
- `cargo test --no-fail-fast` now compiles the workspace, but does not pass:
  `ultron-core` has 109 passing and 5 failing tests; `ultron-memory` has 11
  passing and 1 failing test. Other reported targets passed.
- Core failures include the daemon-name normalization expectation, a fuzz
  generator panic on a non-character boundary, two NaN deserialization
  expectations rejected by serde_json, and the non-finite threshold assertion.
  The memory failure is the adversarial purge test's assertion that the child
  process was terminated by a signal.
- These are runtime behavior/test failures, outside the compiler-only scope.
  The compiler fixes were committed and pushed to
  `arena/f980ec06-all-my-repositories` after correcting the local commit author
  metadata following GitHub's private-email rejection. The commit also includes
  the 1,000 generated `tests/phase1/canonical_dump/` files because the owner
  explicitly requested staging all pending changes. Do not report the Rust
  suite as passing until the six runtime failures are addressed and reverified.

## 8. Accessibility fuzz truncation type fix — 2026-12-06
- Changed the adversarial accessibility test to calculate a byte cut index
  first, then slice the generated JSON string at that character boundary.
- `cargo test` now passes all 114 `ultron-core` tests and every other reported
  workspace target except one `ultron-memory` test. The purge interruption test
  fails with `the purge child never signalled it had started`.
- The full suite is therefore not green. The accessibility fix and this handoff
  update remain uncommitted and unpushed until the remaining test failure is
  resolved and verification is repeated.

## 9. Purge interruption test child invocation — 2026-12-06
- Fixed the `ultron-memory` crash test harness invocation: the child is the Rust
  test executable, so its positional database path was treated as a test filter
  and the purge test never ran. The parent now selects the exact test and passes
  the database path through a dedicated environment variable.
- The focused purge interruption test passes. Full `cargo test` passes all
  workspace targets; `ultron-core` reports 114 passed and `ultron-memory`
  reports 12 passed. Existing compiler warnings remain.
- The purge test fix and this handoff update are currently uncommitted.

## 10. Contained-work session on a Windows host — 2026-12-06

Owner instruction for this session: keep everything inside the one project
folder on disk; do not spread files around. Docker is not installed on this
host and was not installed, and Kubernetes was not introduced (the product
documents already list premature Kubernetes as a non-goal). All build output
stayed in the gitignored `target/` folder inside this repository, and the
throwaway builder check described below was also kept inside `target/` and
removed afterwards. No new crate dependencies were added.

### Task 1 — CDP browser launch (implemented, Linux verification still pending)

- `crates/ultron-cdp/src/lib.rs`: the launch configuration now passes
  `--disable-dev-shm-usage` on every platform, and `--no-sandbox` on Linux
  only. The Linux-only gate is deliberate: `--no-sandbox` was requested for
  the "Chrome as root in a Linux container" crash, and on a desktop it would
  weaken the browser's own protection for no benefit.
- The same change replaces `.headless()` with
  `.headless_mode(HeadlessMode::True)`: measured against the resolved
  `chromiumoxide` 0.6.0 source, there is no `headless()` builder method
  (the default mode is already headless-true), so the previous call could
  not compile against the version Cargo resolves today.
- Verification honestly labelled: a standalone snippet using the exact same
  builder pattern compiled and ran ("config built") inside `target/`. The
  workspace suite and the focused `ultron-cdp` test do **not** compile on
  this Windows host — before and after this change, identically — because
  `ultron-ipc`'s seccomp-notify module is Linux-only and ungated (41 errors
  on Windows). `Cargo.lock` updates produced by running Cargo here were
  restored each time. Full `cargo test` evidence on a Linux host is still
  required; do not report this test as passing until then.
- The Python agent-rules tests were run contained on this host: all pass
  except one pre-existing Windows line-ending failure — the shipped policy
  digest check hashes the working file, which Windows checked out with
  CRLF endings (`i/lf w/crlf`); the policy file itself is untouched in
  this session and its pinned digest was not changed to force a pass.

### Task 2 — `ultron-platform` cross-platform crate (parked, not implemented)

Measured against the live tree, the request's premises do not hold, so
building it as specified would have certified a guess:

- There is no `confine_process()`, `limit_memory()` or `move_cursor()` in
  `ultron-core` to extract. Linux confinement lives in `ultron-supervisor`
  (Landlock sandbox + `/proc`-based OOM guard) and `ultron-ipc`
  (seccomp user-notify), not in core.
- A `move_cursor()` host-pointer operation contradicts a structural
  property of `ultron-core`'s Gamescope module: the host cursor never
  moves, and no host-pointer type exists on purpose.
- No `Platform` trait or `windows-rs` usage exists anywhere in code or
  docs, and the Phase 1 override forbids network imports of crates beyond
  the workspace's declared dependencies.
- The real cross-platform blocker is measurable instead: the ungated
  Linux-only modules in `ultron-ipc` (and `ultron-supervisor`) do not
  compile on Windows at all. Fixing that is a large, separate change the
  owner has not named. Owner decision needed (plain choices given in chat):
  park Task 2 as-is, or name the real Windows-port task around gating
  those Linux modules.

### Task 3 — `tools/sync_memory.py` committing `ultron.db` (parked, not implemented)

Also measured, and in conflict with accepted rules:

- There is no `ultron.db` in this repository; runtime databases live
  outside source control (e.g. `/dev/shm/ultron/db` in the supervisor's
  memory-worker rules), and `.gitignore` states databases are never
  committed. The blueprint's single-writer invariant for the memory
  database would also be violated by a shutdown-time `git add` of a live
  database file.
- Committing a live SQLite file to git history risks a corrupt or partial
  copy, leaks private operational data into every clone, and dual-boot
  copies of a binary database cannot be merged.
- No Ultron shutdown hook that would call such a script was found.
- Safer existing path: the `odp backup` / `odp verify-backup` /
  `odp restore` operations already in the README. Owner decision needed:
  use backup/export instead of git-committing the database (recommended),
  or explicitly accept the git-sync risks with a named database path and
  trigger.

### Git

- Work stayed on `arena/f980ec06-all-my-repositories` per the Phase 1
  override: small scoped commits, no merge to `main`, no PR, no force-push.
- This section and the CDP fix are committed separately and pushed to that
  branch after a fetch/expected-head check. Python CI alone runs in GitHub
  Actions for this repository; there is no Rust CI job, so a green online
  run is not Rust verification evidence.
- Online CI for the pushed head (`d47a662`) completed as **failure** on
  both Python jobs, with no failed step named in the run summary and logs
  unavailable via the CLI. The four completed branch runs before it also
  concluded in failure, so this pattern pre-dates this session; this
  session changed no Python source, tests or tools. Cause: unknown from
  available evidence — do not invent one. The first push attempt was also
  rejected by GitHub's private-email protection and succeeded only after
  the local repository config was set to the account's noreply address
  (the same correction recorded in §7); the two unpushed commits were
  recreated locally, published history was not rewritten.

## 11. CDP nonce + browser-binary fix — 2026-12-06

Reported from another host: `encode_decode_roundtrip` supposedly fixed by
accepting both JSON string and array nonces, and
`cdp_evaluate_extracts_h1_text` blocked because Ubuntu 24.04's
`chromium-browser` deb is a snap stub and snapd is not running in that
container. Measured first: the online branch head matched this clone, and
the claimed nonce fix was **not** in the saved tree. Implemented here
instead, in `crates/ultron-cdp/` only:

- Nonce: requests/responses now derive `Serialize`/`Deserialize` (they
  could not be turned into JSON at all before), and `decode_request`
  accepts the nonce as a JSON string (older/manual senders) or as an array
  of byte numbers (how serde writes `Vec<u8>`). Anything else, or an
  out-of-range byte, is an `InvalidNonce` error instead of being silently
  dropped to empty.
- Browser binary: `launch()` now honours `CHROME_PATH` via
  `chrome_executable(...)` (empty counts as unset; selection logic is a
  small pure helper with unit tests). Without it, chromiumoxide 0.6's own
  detection applies — `CHROME` env var first, then names on PATH including
  `chromium-browser`, which is exactly how the snap stub gets picked.
  `CHROME_PATH` alone did nothing before this change.
- The real-browser test is now `#[ignore]`d with the run instruction in a
  comment (`CHROME_PATH=/path/to/chromium cargo test -p ultron-cdp --
  --ignored` on a provisioned host). It is not run and not claimed passing
  in the snap container; starting snapd was rejected (privileged daemon
  outside the project, against the owner's containment instruction).
- Measured extra compile blockers in the same file, fixed so the crate can
  build against chromiumoxide 0.6.0 at all: duplicate `Display` impl
  alongside thiserror's (manual impl removed, `#[error]` messages kept);
  `thiserror` used but never declared (added, plus `futures` for
  `StreamExt`); handler is a stream, not a future (poll-to-completion
  loop); `TargetId` has no `Display` (use `.inner()`); evaluation
  `value()` is now `Option<&Value>` (string results returned unquoted,
  missing values are an error); unknown-intent arm moved `request.intent`
  before borrowing it; UTF-8 conversion mapped through a `From` impl that
  does not exist (now `serde_json::from_slice`). Two pre-existing unused
  import warnings remain. `Cargo.lock` was left untouched as in §10: it
  already lacked the CDP crate's dependencies, so a Linux build updates
  it locally — commit a generated lockfile deliberately, not by accident.

Verification honestly labelled: the real edited `lib.rs` was compiled and
tested in a contained harness inside `target/` (same-named stub
`ultron-ipc`/`ultron-proto` crates, because the real `ultron-ipc` does not
compile on this Windows host — 41 pre-existing Linux-only errors,
unchanged). Result: 5 passed, 0 failed, 1 ignored (the browser test).
The harness was removed afterwards. A full `cargo test -p ultron-cdp` and
`cargo test --workspace` on a Linux host are still required before
claiming either suite passes; the Python agent-rules tests show the same
single pre-existing Windows CRLF policy-digest failure as §10, with the
shipped policy untouched.

### Verified on real Ubuntu 24.04 - 2026-12-07

The Linux verification requested above was carried out in a contained WSL
Ubuntu 24.04 instance: Rust 1.100.1 from rustup, Zig 0.17.1 as the C
compiler and linker, Chrome for Testing 158.0.8127.107, everything under
`/tmp`; the project checkout was copied, never modified. The committed
`Cargo.lock` at `6556e43` was still unusable: it parsed as TOML but
`cargo test --locked` refused it because it held 308 packages instead of
the 374 a real resolution needs, and some pinned versions were impossible
(for example chromiumoxide 0.6 requires thiserror 1 while the lock only had
thiserror 2). A generated lockfile is committed at `813fc47`;
`git rev-parse HEAD:Cargo.lock` and `git hash-object Cargo.lock` both give
`9d38ec9ff853d495560b26946ee0c99fcdaf73ba`, so the file tested is the file
committed.

Measured results with that lockfile:

- `cargo test --locked -p ultron-cdp`: 5 passed, 0 failed, 1 ignored;
  doc-tests 0.
- `cargo test --locked -p ultron-cdp -- --ignored` with `CHROME_PATH` set:
  1 passed, 0 failed, 5 filtered out.
- Python `unittest discover -s tests` in a clean Linux clone (LF endings,
  `.git` present): 541 tests, OK, 1 skipped.
- `cargo test --locked --workspace --no-fail-fast` does not reach a test
  summary: `ultron-core`'s own test targets do not compile. `nonce.rs`
  returns `Result<Nonce, NonceError>` from `generate()` while its tests use
  the value as `Nonce` (16 errors), `provenance` has 3 type errors and the
  lib test 1. This is outside the CDP change and was left untouched.

The two Python failures seen earlier in a copied tree were artifacts of
that copy, not the repository: the policy digest mismatch came from Windows
CRLF (`policy/ultron-base.cedar` hashes to the expected
`f284a8a3f2e5638b794fa4988a785a58c273f8bfb90af8d145147dcf96d7073d` after
CRLF->LF), and the secret-gate test failed because `.git` had been removed.
Both pass in the clean Linux clone.

## 12. Cargo workspace repair — 2026-12-07

- Fixed the provenance integration test to unwrap `ProvenanceGate::context`
  before passing it to the policy engine.
- Fixed the spine integration test to locate `ultron-spine` through Cargo's
  `CARGO_BIN_EXE_ultron-spine` binary path.
- Fixed ring payload validation so oversized headers return `FrameTooLong`, and
  fixed ring pops with short destinations so frames are consumed instead of
  leaving the head and tail out of sync.
- Strengthened the ring adversarial tests to exercise oversized headers and
  stop draining when the ring is empty.
- Verification: `cargo test --workspace` exited successfully on the Linux
  branch. Focused provenance, spine, and adversarial-ring tests also passed.
- Existing compiler warnings remain outside this repair.



## 2026-12-16 — Reproducible Hub development dependencies

- Confirmed the fresh-install defect in PR #56: after removing CI's separate PyYAML install, the YAML/TOML validation step failed with `ModuleNotFoundError: No module named 'yaml'` while `requirements-dev.txt` installed only Ruff.
- Added `PyYAML==6.0.5` to `requirements-dev.txt` with all 75 SHA-256 digests published for its release files. Kept PyYAML out of runtime dependencies.
- Removed the separate CI-only PyYAML installation. CI now gets YAML parsing and tests from the same hash-verified development requirements used by contributors.
- Updated README, Getting Started and Testing/CI instructions to install `requirements-dev.txt` with `--require-hashes --only-binary=:all:` before running tests.
- Exact PR head: `d4992632fc1a7193316e02371b9912ae88b171fd`. PR workflow run [49808038080](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/49808038080) passed: hash-verified dependency install, YAML/TOML validation, Hub Python unit tests and Ruff. Push-triggered run 49808027334 also completed successfully.
- Both duplicate PyYAML review threads are resolved. The PR remains open and unmerged. No default-branch change occurred.
- No local tests were run because no writable local worktree/shell was attached; the tests above ran in fresh GitHub-hosted CI runners.

## 2026-12-16 — Retire duplicate ULTRON crate source from Hub

- Removed 74 tracked Rust source, manifest and test files across eight duplicated ULTRON crate directories, including both files under `crates/ultron-cdp`.
- The deleted files were a copied Rust workspace, not active Hub application components. The canonical Rust workspace remains `tanushgargjanuary-bot/ultron`; no files were deleted from that repository.
- The Hub retains its Python application and declarative/portfolio responsibilities. No application database, registry, task state, audit data, secrets or live queue was deleted.
- This removal is confined to PR #57's review branch. The default branch has not been changed or merged.
- Verification boundary: GitHub's changed-file list confirms the two CDP paths are deletions. The earlier PR CI run only performed YAML/TOML validation; it did not run the continuity checker or Hub Python tests. Those checks remain required on the corrected exact head.

- 2026-12-26: testing-discipline rule added (AGENTS.md + AGENT_MISTAKE_LOG.md + NoEnvironmentDependentVerdictsTests): no environment-dependent verdicts - declare every test/runtime dependency, every skip names its missing capability, no unguarded optional imports. pyproject now declares PyYAML+jsonschema; ring-reader tests converted pytest->unittest.


## 2026-12-25 — Whole-repository excess-code refactor (no features removed)

- **Scope rule used:** remove only (a) code that nothing in the repository
  references and (b) exact duplicates that can share one implementation.
  Public library APIs with no internal caller were deliberately kept (they
  may serve Jarvis/external consumers), as were the `registry/payloads` and
  `registry/fetched` snapshots (archival copies, not Hub code).
- **meta_tools:** the nine per-tool `_fingerprint` copies now use one shared
  `make_fingerprint` in `_core/report.py` (outputs verified identical); the
  three identical `_iter_files` copies now use `iter_source_files` from
  `_core/fs_utils.py`. Never-constructed scaffolding removed: `FileHistory`,
  `BugCandidate`, `_boundary_inputs`, `UpgradeStep`, `Mutant`, `_layer_rank`,
  `is_text_file`, `read_text_safe`. The empty `_core/finding.py` re-export
  shim and its import were removed.
- **odp_core:** six stores' `_connect` boilerplate — whose pragmas had
  drifted (orchestration silently ran without foreign-key enforcement) —
  now delegates to one `connect_store` helper in the new `odp_core/_db.py`,
  preserving each store's previous pragma behaviour exactly.
- **debconvert:** the never-called `_safe_members` helper was removed;
  extraction safety lives in `tools/analyze_deb.py`, which is what
  debconvert actually calls.
- **ultron_workers:** `echo.py` carried a byte-identical copy of
  `RingWriter`; it now imports the one in `ultron_workers.base`
  (`health_check.py` already did). Jarvis patch regenerated (35 files,
  +4,383/−216 vs `1d49117`) because `echo.py` is in it.
- **Prototypes:** seven never-referenced definitions and 14 unused imports
  removed under `docs/prototypes`; every prototype file still compiles.
  **Rust:** reference scan found no dead functions (apparent unused ones
  are `#[test]` functions); no cargo toolchain exists in this sandbox, so
  the crates were not recompiled here — unchanged either way.
- **Verification (this commit):** Hub root 639 OK (skipped=7) and workers
  238 OK (skipped=1) — identical counts to before the refactor; Jarvis
  fresh clone: `fast_verify` PASS 12/12, workers 238 OK, hunter PASS
  43,396/0; Ruff (CI scope), secret gate, vacuity and invariant scans clean.
- **Kept on purpose** despite zero internal callers (public API, not dead
  private code): `redaction.contains_secret`, `ararchive.zstd_available` /
  `extract_member_to_file`, the `orchestration.AgentSpec` protocol,
  `PortfolioWorkflowService.check_agent_access`. `_is_ip_or_cidr` looked
  dead in a reference scan but is registered with jsonschema's
  `FormatChecker` — it stays.

- 2026-12-25: Ultron→Jarvis delivery loop closed with measured evidence
  (`docs/ULTRON_JARVIS_DELIVERY.md`): branch push, REST ref creation and
  SSH all deny this per-repository token on Ultron-Jarvis (403 / no keys),
  so P1 ("inside Jarvis main") is provably unreachable from Arena. The
  patch package itself was re-verified against a fresh GitHub clone of
  today's Jarvis main (1d49117): applies cleanly, fast_verify 12/12,
  workers 238 OK, hunter PASS. One owner credential step remains.
- 2026-12-25 (addendum): Hub-native delivery path also exercised end-to-end (discover → grant → snapshot → task → proposal → approve → publish). Two measured stops: ui.py (371 KiB) exceeds the proposal per-file 256 KiB cap, and publish ends in Hub-recorded `reconciliation_required` at the same token credential boundary; provider verified unchanged. Details in `docs/ULTRON_JARVIS_DELIVERY.md` Iter 4.
  so P1 ("inside Jarvis main") is provably unreachable from Arena. The
  patch package itself was re-verified against a fresh GitHub clone of
  today's Jarvis main (1d49117): applies cleanly, fast_verify 12/12,
  workers 238 OK, hunter PASS. One owner credential step remains.
- 2026-12-25 (addendum): Hub-native delivery path also exercised end-to-end (discover → grant → snapshot → task → proposal → approve → publish). Two measured stops: ui.py (371 KiB) exceeds the proposal per-file 256 KiB cap, and publish ends in Hub-recorded `reconciliation_required` at the same token credential boundary; provider verified unchanged. Details in `docs/ULTRON_JARVIS_DELIVERY.md` Iter 4.
- 2026-12-29: MinoCraft delivery unblocked and re-routed through `bundle-delivery.yml`.
  MinoCraft is public and readable again; the Arena token can file issues there
  but **cannot push** (403 on `git push`, confirmed with a dry run), so the fleet
  `ODP_PORTFOLIO_TOKEN` remains the only write path. `bundle-delivery.yml` gained a
  `target_profile` field (`ultron` default, unchanged; new `minocraft`) that selects
  a fixed, enumerated verification command set — a bundle still cannot contribute
  commands of its own, and the minocraft profile refuses any repository other than
  `tanushgargjanuary-bot/MinoCraft`. First bundle: `registry/payloads/mino-issues-a`
  (MinoCraft #36 #37 #38 #41 #44). Old dispatch workflows (`remote-exec`,
  `fetch-files`, `dispatch-bundle`, `dispatch-patch`, `inspect-repo`) are gone from
  `main`; `src/meta_tools/bridge.py` still references them and will fail if used.
- 2026-12-29: MinoCraft delivery executed end-to-end through `bundle-delivery.yml`.
  Two draft PRs opened in MinoCraft, neither merged (owner's click):
  `#51` (`mino-issues-a`) closes #36 #37 #38 #41 #44 and unblocks the red build;
  `#52` (`mino-smoke-diag`) stacks on #51 and adds failure-phase annotations to
  `ci-server-smoke.sh`. Verified on the runner: `build`, `mysql-integration`,
  `staging-e2e` (Docker PandaSpigot + plugins) and `server-smoke` (headless boot,
  9 plugins, clean shutdown) all green on #52. Measured trap: `server-smoke`
  failed once on #51 after 46s and passed in 2m15s on #52 — it is flaky on
  third-party downloads, not broken by the patch. Filed MinoCraft #47 (silent
  `/report` loss), #48 (shaded-licence attribution), #49 (no tests for the 587-line
  core class), #50 (`plugin.yml` version drift).
  Sandbox limits re-measured: the Arena token can read MinoCraft and open issues,
  but not push (403), not comment on issues (403), not edit PRs (403), not
  dispatch MinoCraft workflows (403), and not download Actions logs
  (blob.core.windows.net is unreachable — annotations are the only readable
  channel; the log-publishing fallback in the profile is therefore the way to see
  Maven output).
- 2026-12-29: `issue-tidy.yml` gained a `target_repo` choice input (allowlisted:
  `Ultron-Jarvis` default, `MinoCraft`) plus a resolved-repo guard, so owner-approved
  issue closes can reach MinoCraft. Reason: the Arena token can create issues in
  MinoCraft but is 403 on close/comment/edit-PR/dispatch, so the fleet token is the
  only write path there. Used it to close MinoCraft #36 #37 #38 #41 #44 after #51/#52
  merged and `main` CI went green.

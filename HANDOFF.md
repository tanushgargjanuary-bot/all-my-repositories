# Agent Handoff — `all-my-repositories`

> **Read `docs/OWNER_COMMUNICATION.md` first.** The owner is not a programmer:
> reply in simple bullets, only what they must know or decide, no code or file
> lists unless asked.

## 0. Plain status for the owner (read this aloud)

- **Approval rule changed by the owner (2026-12-05).** Merge, deploy, permission
  and security-setting changes no longer need a fresh approval each time.
  **Deleting a repository still needs the owner.** See ADR 0009.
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

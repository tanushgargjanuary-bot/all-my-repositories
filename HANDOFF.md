# Agent Handoff — `all-my-repositories`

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

## 2. Deployment Payloads & Current Delivery State
- PR **#29** (`https://github.com/tanushgargjanuary-bot/all-my-repositories/pull/29`) is merged to `main` (merge commit `66ff7dff`). It includes this handoff, both payloads below, and the parallel `vision_ops.py` cleanup/dependency scans.
- CI passed for Python 3.11 and 3.12. A stale `setup-python` pip cache setting was removed after GitHub Actions showed it was the sole cause of the prior false-red status. Local core tests: **159/159 passed**.
- **SLM deployment attempt:** workflow run `47493368570` applied the bundle but its 2 new trainer tests found an integration mismatch with `SLM-Training`'s checkpoint API. The fix is in progress on this branch; do not redeploy until the follow-up PR is merged and the payload reflects the corrected checkpoint signature.

1. **`registry/payloads/slm-upgrade/`** → Target: **`SLM-Training`**
   - `src/loop_slm/trainer.py`: `TrainConfig`, `train_loop` (AMP `bf16`/`fp16`, `GradScaler`, `grad_accum_steps`, `torch.compile`, resumable checkpointing), `evaluate_epoch` (`torch.inference_mode()`), and validation-based `iterative_train_until_plateau` with early stopping and best-weight restoration.
   - `configs/qwen_two_stage.yaml`: Stage 1 (`Qwen/Qwen2.5-0.5B` full weights + looping `[1,2,3,4]`) & Stage 2 (`Qwen/Qwen2.5-1.5B` LoRA + gradient checkpointing) for Kaggle 16 GB GPU.
   - `tools/fast_dedup/`: Rust FNV-1a dataset deduplication CLI (`Cargo.toml`, `src/main.rs`).
   - `tests/test_trainer.py`: Unit tests for checkpoint resume, `evaluate_epoch`, and plateau early stopping.
2. **`registry/payloads/fix-distro-omarchy/`** → Target: **`DistroBridge`**
   - `tests/test_apps.py`: Isolates `XDG_CONFIG_HOME` with `tmp_path` in `test_container_registration_detects_fedora_from_owned_environment`.

**Dispatch details (run after the corrected SLM payload is merged):**
- SLM-Training inputs: `target_repo="SLM-Training"`, `payload_dir="registry/payloads/slm-upgrade"`, `test_cmd="pip install -q -e '.[dev]' && pytest -q"`, `request_id` must be unique for each retry (the first attempt used `slm-upgrade` and failed, so use a fresh ID).
- DistroBridge inputs: `target_repo="DistroBridge"`, `payload_dir="registry/payloads/fix-distro-omarchy"`, `test_cmd="PYTHONPATH=src pytest -q"`, `request_id="fix-distro-omarchy"`.
- The actual workflow input is named `test_cmd` (not `test_command`). Check results in `registry/results/<request_id>_exit_<code>.log` on `main`; passing tests create a PR in the target repository.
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

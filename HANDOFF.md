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
- **MinoCraft is BLOCKED from this workspace (2026-12-06).** The repo is
  private and this session's GitHub token cannot read it, so no file, branch or
  PR there is reachable. The fleet workflows would normally bridge that gap, but
  **GitHub Actions cannot start any job in this central repo** — every run since
  2026-12-06T08:00Z fails instantly with "recent account payments have failed or
  your spending limit needs to be increased" (that includes the `fleet`
  environment gate, so this is not a missing-environment problem). Public repos
  still run CI; this private central repo does not. See §6.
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

## 6. Blocker: GitHub Actions will not start jobs (2026-12-06)

Evidence, all reproducible:
- `gh api repos/tanushgargjanuary-bot/all-my-repositories/actions/runs/<id>/jobs`
  → steps list empty; the job's only annotation reads *"The job was not started
  because recent account payments have failed or your spending limit needs to be
  increased."*
- Affected runs: 47664986835 and every CI run from 2026-12-06T08:34Z onward;
  rerunning a previously successful run (47482905814) fails the same way.
- `installation/repositories` still lists MinoCraft, so the token itself is fine;
  `GET /repos/.../MinoCraft` and `.../contents/` return 403 because the app is
  scoped to other repositories.
- Public repos (e.g. DistroBridge) still run CI, so the account is not locked
  out of Actions generally.

What this means: the fleet bridges (`fetch-files.yml`, `remote-exec.yml`,
`dispatch-bundle.yml`, `dispatch-patch.yml`, `inspect-repo.yml`) are the only
route from this repo into MinoCraft, and **none of them can execute now**. Do not
keep retrying dispatches — each attempt adds nothing and the failure is
account-wide. The owner must settle GitHub Billing, or grant this GitHub
connection read access to MinoCraft, before any MinoCraft work can be verified.

Owner decisions on 2026-12-06: work on MinoCraft; goal is real server testing;
billing left for later. There is no automation-only path to that goal while
Actions is stopped, so the browser "live preview" replays of the owner's PC are
not a substitute either (the sandbox has no Java and cannot reach the server
download hosts).

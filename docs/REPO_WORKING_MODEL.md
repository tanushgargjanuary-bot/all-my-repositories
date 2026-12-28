# How this repository is meant to work — the working model

Written 2026-12-27, after the Ultron → Ultron-Jarvis delivery loop
(Iters 1–6 in `docs/ULTRON_JARVIS_DELIVERY.md`). Everything below was
**measured**, not assumed. When a future session's memory of this
document conflicts with fresh measurement, trust the measurement and
update this file. This is the single place that records how work
actually moves through this Hub; task records
(`docs/ULTRON_JARVIS_DELIVERY.md`, `HANDOFF.md`) hold the history.

## 1. What the Hub is for

This repository (`all-my-repositories`) is the owner's private central
control plane for their whole portfolio — and, by the owner's explicit
design, **the delivery channel into sibling repositories**. Verified
work built here travels into a target repo (today: `Ultron-Jarvis`)
through this Hub's own mechanism, not by hand-copying and not by
ad-hoc pushes. "The Hub was exactly made for this" (owner, 2026-12-27).

Target repositories stay authoritative for their own source and
provider state. The Hub never grants a permission that the executing
identity does not already hold (see §2 — this bit hard, repeatedly).

## 2. The two credential planes (measured — do not re-derive)

There are two different identities, with different powers. Confusing
them cost four iterations.

| Operation | Arena sandbox token | Hub Actions (`ODP_PORTFOLIO_TOKEN`, env `fleet`) |
| --- | --- | --- |
| Read any portfolio repo | yes | yes |
| Push branch / open PR in **this** Hub | yes | yes |
| Merge a PR in **this** Hub | yes (via `gh pr merge`) | — |
| Push / branch / PR in **Ultron-Jarvis** | **no** (403) | **yes** (proven, runs `52170927645`+) |
| Mark-ready / merge / close a PR in Ultron-Jarvis | **no** ("Resource not accessible by integration"; base-branch policy refuses) | not attempted by design — the workflow never merges |
| Read Actions run logs | **no** (`results-receiver…` EOF) | n/a |

Standing facts:

- Env `fleet` holds `ODP_PORTFOLIO_TOKEN`; `GH_PAT` is absent from
  both candidate environments (measured). The workflow reads the
  token from the `fleet` secret into `GH_PAT` env.
- The last step of any Ultron-Jarvis delivery — mark-ready + merge —
  is **the owner's click in the GitHub UI**. No automation here may
  do it, and no agent should burn loops re-testing it.
- Dead routes, measured denied, do not retry: direct Arena push to
  Jarvis (403), REST ref-create (403), SSH (no keys), Hub
  proposal-publish (256 KiB/file cap cannot carry Jarvis `ui.py`;
  publish stalls at the same credential boundary), sandbox
  mark-ready/merge/close on Jarvis PRs (403).

## 3. The delivery mechanism (the intended route)

`.github/workflows/bundle-delivery.yml` on this repo's `main`, fed by
a bundle under `registry/payloads/<bundle-id>/`
(`manifest.json` + `change.patch`). The workflow:

1. validates the manifest (`target_repo`, `base_sha`,
   `branch_prefix`, `title`, `body`);
2. clones the target at `base_sha` and the Hub bundle;
3. `git apply --check`, applies the patch;
4. installs the target's `requirements.txt` if present (bare runners
   lack the target's deps — measured `ModuleNotFoundError: httpx`);
5. verifies in the target: `fast_verify.py`, workers tests, hunter
   (stage markers `STAGE=` name the failing step in annotations);
6. real run only: pushes `feat/<prefix>-<run_id>-1` and opens a
   **draft** PR. It never merges. `dry_run=true` stops before push.

**Order of operations matters:** the workflow reads the bundle from
Hub `main`, so the sequence is always *commit on the arena branch →
PR → merge to Hub `main` → dispatch*. Dispatching before the merge
delivers the previous bundle.

Current bundle: `ultron-workers-integration-20261225` → Ultron-Jarvis
base `1d49117260b9…` (36 files). Its delivery loop, evidence and
perfection definition live in `docs/ULTRON_JARVIS_DELIVERY.md`.

## 4. Perfection, defined (for any delivery through this Hub)

Perfect = **all** of: **P1** provenance (target `main` diff from base
is exactly the bundle delta; patch reverse-applies) · **P2** target
self-check green on a fresh clone · **P3** component suites at their
established counts · **P4** repo scanners green · **P5** no collateral
loss beyond the delta · **P6** honest record in Hub docs.
**Veto:** claiming success without fresh-clone evidence on the real
target `main`. A green local run is a hypothesis; CI on the target
branch is the measurement.

## 5. How the target's CI actually works (Ultron-Jarvis, measured)

Do not assume the target's `requirements.txt` is what CI installs.

- **`fast-checks.yml`** ("fast offline gate", 3.12): ruff (pinned in
  `requirements-dev.txt`) + `requests`/`jsonschema`/`httpx` only.
  Steps: `git diff --check` over the change range → lint ratchet
  (`scripts/lint_ratchet.py`, rules E4/E7/E9/F on changed files vs
  base — pre-existing findings don't count) → `fast_verify.py` →
  **map step**: `python scripts/map.py --write`, then
  `git diff --quiet -- docs/MAP.md` must hold.
- **`verify.yml`** ("linux — suite and instruments" / "windows — the
  machine the claims are about"): a **deliberately lean** pip set
  inline in the workflow (PyQt6, numpy, sounddevice, google-genai,
  httpx, mss, psutil, pillow, requests, bs4, jsonschema,
  cryptography, faster-whisper, pinned ruff) + apt Qt/audio/X libs.
  Linux runs `scripts/verify.py` (`QT_QPA_PLATFORM=offscreen`), then a
  **separate proof-gate step** (`scripts/ci_linux_proof.sh` →
  `scripts/proof_gate.py`); Windows runs native checks, then
  `verify.py --test-shards 2`, then `proof_gate.py`. A job can fail
  in the proof step with the whole suite green — check both.
- `verify.py` stages, in order, stopping at the first failure:
  parse-all → regression suite + 1000 stress scenarios → 15 seeded
  mutations (`check_mutations.py`) → module-map organisation
  (`map.py` plain: every module has a docstring and a naming test) →
  stray-files check. Locally the suite can fail early on sandbox env
  reasons and never reach the later stages — run the later stages
  directly (`check_mutations.py`, `map.py`) instead of assuming.
- **`rust.yml`**: `rust / test` is **flaky on Jarvis's side** — FAIL
  on baseline `main`, PASS on PR #114, FAIL on PR #115, identical
  Rust code (the bundle contains no Rust). A red here is not
  evidence against a Python patch; a re-run is the lever.
- **CodeFactor**: posts 44 minor notices under Ruff rules *stricter
  than Jarvis's own gate* (BLE001/B110/S110 fail-soft probes, UP045,
  SIM117, RUF022, complexity-16…). Deliberately not chased — several
  fight documented fail-soft design. Owner may override/waive.

### Jarvis-side traps (each cost a CI round; all measured)

1. **`scripts/map.py --check` is not a check.** It prints the map and
   exits 0. The real check is regenerate → `git diff --quiet`. And
   regenerate the map **last**, after every other edit — line counts
   move. (See mistake log, 2026-12-27.)
2. **Complexity ceiling.** `tests/test_suite_assistant.py`
   `TheCeilings` counts complex functions (≥19 branches) against a
   ceiling (108 at delivery time). New code must stay under it —
   table-driven dispatch, decomposition. The test's own words:
   "fix it or lower it, do not raise the ceiling." **Never raise
   the ceiling to land a patch.**
3. **Proof-gate claims are behaviour contracts.**
   `claim_metacognition` requires the ledger to be one local file
   *from first use* — the first record must create it (later records
   may batch). Any change to metacog/decision/tool-catalogue
   behaviour can flip a claim; run `proof_gate.py` before merging,
   not after CI does.
4. **Lean-deps discipline.** A test that imports a package outside
   `verify.yml`'s inline list passes in a full local venv and fails
   CI. Declare it or guard it (skip naming the missing capability —
   same rule as this Hub's `AGENTS.md` testing discipline).

## 6. Diagnosing target CI from this sandbox

- Runner logs are unreachable (`gh run view --log-failed` dies with
  `results-receiver… EOF`). Check-run annotations often say only
  "Process completed with exit code 1" (+ a simulated-fixture string
  from `tests/test_tool_contract.py`). **Do not guess from those.**
- The working method is a **faithful local replica**: build a venv
  with the workflow's exact pip list, run the same scripts
  (`verify.py`, `proof_gate.py`, `check_mutations.py`, `map.py`)
  on patched vs clean trees, and diff the failure sets. The delta
  is the evidence; identical failures on both trees are environment
  (this sandbox cannot apt-install — Debian mirrors unreachable —
  so Qt-importing tests error on *both* trees for missing system
  libraries while CI runners, green on clean `main`, have them).
- Windows cannot be run here. Say so, label Windows conclusions as
  inference from the shared tree, and let CI arbitrate.
- Always check the baseline: is the job green on target `main` at
  the base SHA? (`gh run list --workflow … --branch main`.) A red
  that exists at base is not yours to fix inside a delivery bundle.

## 7. This Hub's own gates (before any commit)

- Root tests need `PYTHONPATH=src:python:.` (without `src` they fail
  for invocation reasons, not code reasons).
- Secret gate: `tools/check_secrets.py`. Lint gate scope:
  `ruff check src python tools tests codespace_verify.py` (whole-repo
  ruff floods pre-existing prototype findings by design).
- `tests/test_agent_rules.py` mechanically protects the DistroBridge
  wrapper mode, the container walkthrough route, and owner guidance —
  a deletion there must fail the build. Read `AGENTS.md` +
  `docs/AGENT_MISTAKE_LOG.md` before removing anything.
- Workflows are hygiene-checked (no auto-merge, no bare
  `git push --force` — CI fails if either returns).
- Patch files legitimately contain `"+ "` context lines for blank
  target lines; `git diff --check` flags them inside `.patch` files.
  That is format, not dirt — judge whitespace in the *target* tree.

## 8. Records discipline (so the next session inherits truth)

- `HANDOFF.md` §0: owner-facing plain bullets, updated after
  meaningful work. Technical truth lives in docs, not chat.
- Delivery loops append an Iter section to their record doc
  (`docs/ULTRON_JARVIS_DELIVERY.md`): what was measured, what was
  wrong, what changed. Correct mistakes in a later Iter; never
  rewrite the earlier Iter's claims silently.
- Mistakes go in `docs/AGENT_MISTAKE_LOG.md` using its skeleton —
  root cause, general class, rules adopted, mechanically checked.
- Update **this file** when a measured fact changes (new secret,
  new workflow step, a flaky check stabilises…). A stale working
  model is worse than none, because it gets believed.

---
*Current snapshot (2026-12-27, Iter 8): draft PR #117 in Ultron-Jarvis
(integration + coherence pass + README coherence, 50 files vs
`1d49117`) is green on every check except CodeFactor's style notices
(rust/test passed this round) and awaits the owner's merge click;
drafts #113–#116 are superseded by #117 and await the owner's close;
Jarvis `main` is still at the bundle base `1d49117` until that click.
Re-measure before quoting this snapshot.*

# Changelog

## 2026-12-05 — The frozen blueprint, checked against the machine

The ULTRON blueprint v1.1 declares itself frozen and tells agents to stop and ask when the
contract and reality disagree. So the contract was executed rather than admired, and seven
places disagree with it in ways that stop Phase 1:

- **`beliefs.proposition_hash UNIQUE`** vs §2.6 "both rows retained" on supersession — the
  second insert fails, so Phase 3 gate 7 is unreachable through the documented schema.
- **`events.dag_node_id NOT NULL`** vs §3.1's `dag_node_id: null` transcript — the first
  thing the system does writes a row the schema forbids.
- **Landlock "kernel ≥ 5.15"** vs per-port TCP rules — those are ABI 4 / Linux 6.7, and on
  older kernels the rights are *silently dropped*, so the sandbox reports success with
  unrestricted network. Also: Landlock filters by **port, not address**, so
  `127.0.0.1:9222..9300` permits any host on those ports; and it covers no UDP/raw/netlink.
- **`deny_syscalls(SYS_ptrace)`** vs the T1–T3 tiers, which all need ptrace, in a topology
  where every worker is sandboxed.
- **`a11y` may exec only python** vs Phase 2 gate 1 "`ui.launch` launches Slack".
- **Crypto-shred** tombstones a row that was plaintext; the WAL keeps it until a truncating
  checkpoint (reproduced), so "cryptographically unrecoverable" needs encryption at rest
  plus `secure_delete` plus checkpoint — specified, not assumed.
- **`synchronous=NORMAL`** for a log whose purpose is evidence.

Plus ten "passes review, fails in practice" items (tensor slab lifetime across two rings,
`SUPPORTS` arithmetic that can exceed 1.0, a HUD key that is secretly a kill, a Lean Gate 1
that is vacuously true for a deny-everything harness, and the fact that
`cedar-policy/cedar-spec` already *is* the Lean model the blueprint proposes to hand-write).

`tests/test_blueprint_contracts.py` keeps it honest: 4 tests assert the v1.1 schema breaks,
11 assert the proposed amendment works (one active version per proposition, transcripts
without a DAG node, gaps in `causal_seq` being normal, monotone confidence).

## 2026-12-05 — The modpack release that was never a release

The owner looked at the modpack repository, saw "1 tag" and no release, and asked why the
pack is not downloadable. The answer was in the release's own settings: it is marked
**prerelease** with `make_latest: false`, so GitHub deliberately keeps it out of the
sidebar. Nothing was broken; the flag did what it says.

The fix is not "tick a box", because that release only holds the sync EXE, which updates
config in an instance the player already made. A real one-file download is a `.mrpack`:

- `tools/modpack_release.py` builds one and, more importantly, **verifies it the way a
  launcher reads it** — real zip, index at the root, `formatVersion: 1`, every entry with
  size and both hashes, no path escaping the instance, and (with `--mods-dir`) every jar
  re-hashed against the source folder.
- Two modes, and **no third mode where it half works**: `link` needs a URL per jar
  (refuses otherwise, naming the jars); `bundle` carries the jars in `overrides/mods/`.
  Refusing beats writing a pack that imports to an empty instance.
- 30 tests, most of them bad packs that must be rejected.
- `docs/MODPACK_RELEASE.md` has the Windows commands, what the release notes must say
  about licences, and why the CurseForge export stays incomplete (numeric IDs do not exist
  until each mod is registered there).

No release was created and no repository setting was changed: publishing files is the
owner's call, and this is the tool plus the exact commands.

## 2026-12-05 — Third scan round: 21 more findings, and the gaps scanners miss

"Find more and fix all" produced a third round, because each scanner setting looks at a
different set of files.

- `zizmor --persona=auditor --collect all` (the widest setting: composite actions and the
  Dependabot config, not just workflows) found **21 × `secrets-outside-env`**. Every
  workflow reading `ODP_PORTFOLIO_TOKEN` now names `environment: fleet`, so the secret
  can be scoped and protection rules can apply. **One manual step remains for the owner:
  create the `fleet` environment** — recorded in `docs/WORKFLOW_HARDENING.md`.
- **Hash-pinned tooling:** `requirements-dev.txt` pins ruff 0.17.6 *and* the SHA-256 of
  all 17 wheels, installed with `--require-hashes --only-binary=:all:`. **The first
  attempt was broken in a way CI caught and a local dry-run could not:** a comment after
  a hash on a continuation line makes pip end the logical line, so it ignored every
  remaining hash. `tests/test_requirements_pins.py` now creates a pristine venv and
  installs the file, because that is the only way to prove a pin file works.
- **A composite action** (`.github/actions/setup`) so the Python version and toolchain
  are decided once instead of in eleven files.
- **Provenance on generated PRs:** `rollout-standards`, `batch-fleet`, `dispatch-patch`
  and `dispatch-bundle` now put the source commit and run URL in the PR body.
- **Shell:** 33 `run:` blocks extracted, `bash -n` and `shellcheck -S info` clean; five
  unguarded `cd` calls now `cd X || exit 1`.
- **`check_workflow_hygiene.py` gained two rules** (21 tests): one pin per action across
  all workflows, and an `environment:` wherever a secret is used. Version comments on
  every pinned action, so a reader can tell what the hash is.
- **`check_secrets.py`** now scans lock files and build manifests regardless of size —
  a credential pasted into a lock file would previously have been skipped by the size cap.
- Measured and **rejected**, with reasons in `docs/WORKFLOW_HARDENING.md`: `pip-audit`
  (reports only the sandbox's own `setuptools`, which this project does not ship),
  `mypy` as a global gate, `interrogate`, `vulture`'s two false positives.
- Tests: 457 -> 461.

## 2026-12-05 — Verified at the strictest setting: 22 more findings, also fixed

Asked whether the 91 findings were really all fixed, the honest answer was "yes at the
default setting, and that is not the same as zero". Re-running `zizmor` with
`--persona=pedantic` (which suppresses less) found **22 more**, all genuine:

- 26 missing version comments on pinned SHAs — a reader could not tell what the hash was;
- 9 workflows with no `concurrency` limit, so two runs could race the same registry paths;
- 9 permission scopes with no stated reason;
- 8 × `contents: write` where every push actually authenticates with
  `ODP_PORTFOLIO_TOKEN`, so the workflow token needed nothing (the one real writer,
  `sync-portfolio`, keeps it with the reason inline);
- 11 unnamed jobs, which shows in the UI as a failing check called "job".

All fixed. `zizmor --persona=pedantic .` and the default run both now report
**"No findings to report"**, and `--min-confidence=low` agrees.

`tools/check_workflow_hygiene.py` gained a fifth rule — the workflow token may not
grant `contents: write` without the allow-marker — because that was exactly the
loophole the stricter scan exposed. The marker may sit on the line or in the comment
block above it; either way it is visible in a diff.

Re-verified after the change: all 33 `run:` blocks extracted and `bash -n` + `shellcheck`
clean, 457 tests, ruff, secret scan (232 files) and workflow safety all green.

## 2026-12-05 — All 91 workflow findings fixed, and a gate so they cannot return

The owner asked whether the security findings were fixed and, if not, to fix all of
them. They were not; now they are.

- **91 → 0** zizmor findings across all 11 workflows:
  - **39 template injections** fixed by passing operator input through `env:` and
    quoting it, never pasting `${{ }}` into a `run:` script. `dispatch-patch`'s
    `test_cmd` was being pasted as a bare command; it is now `bash -c "$TEST_CMD"`.
  - **24 unpinned actions** pinned to the same commit SHAs `ci.yml` already used.
  - **20 checkouts** given `persist-credentials: false` where the job does not push.
  - **5 permission blocks** narrowed, `batch-fleet`'s write scope moved from the
    workflow to the single job that pushes.
  - **2 dependabot cooldowns** (7 days) so a freshly-published, possibly compromised
    release is not adopted immediately.
- `tools/check_workflow_hygiene.py` + 14 tests: enforces pinning, no expression in a
  `run:` block, an explicit `permissions:` block and no leaked credentials — planted
  defects prove the gate can fail. Wired into CI.
- Verified by extracting every modified `run:` block: `bash -n` clean, `shellcheck`
  clean apart from an unscoped-`cd` warning, and the changed data paths executed
  (`batch-fleet` matrix parsing, `fetch-files` path splitting, `batch-fleet` action
  branch) to prove the shell still does what it did.
- The gate caught one of its own false positives during development (a `matrix:`
  expression is not shell); the scanner now reads only the real `run:` body.
- Tests: 440 -> 454.

## 2026-12-05 — The three GitHub findings explained without jargon

The owner asked what `template-injection`, `unpinned-uses` and `artipacked` mean, and
why a private repository still needs them fixed.

- `docs/SECURITY_FINDINGS_EXPLAINED.md`: label vs exact copy, typed text pasted into
  a command, and a password left in the folder. Includes the March 2025
  `tj-actions/changed-files` incident (23,000 projects, CVE-2025-30066) as the
  one-minute explanation of why a label is dangerous.
- Measured, not asserted: **no workflow uploads artifacts today**, so `artipacked` is
  currently harmless and is a warning about a future change; all 35 injections are in
  owner-only workflows, so the risk is a mistyped value rather than a stranger; the
  only workflow anyone can trigger, `ci.yml`, is also the only one already pinned and
  read-only.
- Honest ranking: `permissions` first (a token that cannot write cannot be abused),
  then pinning (24 lines, `dependabot.yml` already watches `github-actions`), then
  `env:` passing, then `persist-credentials: false`.

## 2026-12-05 — Eleven checking tools, measured rather than recommended

Every candidate was run against this checkout. The full ledger, with findings and
rejections, is `docs/CHECKING_TOOLS.md`.

- **Best find: `zizmor` (GitHub Actions).** 35 `template-injection`, 24
  `unpinned-uses`, 20 `artipacked`, 5 `excessive-permissions`. Concrete case:
  `batch-fleet.yml:27` interpolates `inputs.repos` straight into a shell command;
  `code-review.yml:43` writes a user-controlled value into a *path*. Not fixed in
  this change — 10 of 11 workflows are owner-dispatched and each fix is separate —
  but recorded as the next task with severity order.
- **Two real fixes from `bandit`:** `odp serve` and `serve_portfolio` bound to
  `0.0.0.0` by default (a single-user tool reachable from every device on the
  network) — now loopback, with tests; and an `assert` in a transition invariant
  that vanishes under `python -O` — now an `ODPError`.
- `coverage`: 83% of 4,211 statements; `terminal.py` is the real gap at 67%, so it
  becomes a target list rather than a CI percentage gate.
- `radon`: `cli.py:main` is rank **F (49)** — the largest single complexity win and a
  mechanical split.
- **Rejected on evidence:** `interrogate` (39% docstrings — the metric does not fit
  this project), `mypy` as a global gate (44 errors, 39 of them inference noise;
  adopt per module instead), `vulture`'s two hits (both are `http.server` overrides
  whose signatures are fixed).
- **Free and clean:** `codespell` 0, `yamllint` 0.
- Tests: 435 -> 440.

## 2026-12-05 — Lean: no, and the exhaustive checker that answered it

Asked whether the Lean proof assistant helps this project.

- **Verdict: no, for now, with a stated trigger to revisit.** Lean earns its cost on
  unbounded state (concurrency, protocols, cryptography, compilers). The rules that
  must not be wrong here are finite tables, and a loop over all 576 combinations is
  the same proof a Lean theorem would give, without a toolchain.
- `tools/rule_prover.py`: 11 named properties over the merge gate
  (`promotion.py`) and the task lifecycle (`state_machine.py`), exhaustively.
- **It found a real ordering bug.** `decide_promotion` checked "mergeability unknown"
  before "checks failed", so a failed check could be answered with `WAIT — retry
  later`, for something that can never succeed. No hand-written test covered
  `checks=failed AND mergeable=unknown`. Fixed, with the counterexample named in the
  regression test.
- The checker is tested by planting broken rules, because a check that cannot fail
  is not a check.
- `docs/FORMAL_METHODS.md`: what Lean is, why it is not the answer here, where it
  would be, and what the exhaustive checker does **not** prove.
- Tests: 421 -> 435.

## 2026-12-05 — Hybrid architecture: the pairs, found by evidence

The owner asked why the two approaches were not combined. The honest answer is that
the recommendation was already the hybrid — Option C in the decision prompt, scored
15 against 11 and 17 — and the missing piece was **which pairs** qualify.

- `tools/coupling.py`: `find` locates genuinely coupled pairs from proof, not
  opinion: a subtree merge already in the consumer's history, a file naming the
  donor's repository, or a `coupled_with` declaration. `plan` prints the exact
  `git subtree` commands or refuses the pair — visibility split, donor over 50 MB,
  or donor being a public product with its own CI — and never executes anything.
  25 tests, using real `git subtree add` rather than a fabricated log line.
- `manifest.json` gains `coupled_with`, preserved across `manifest` and `sync`, so
  intent (which only a human knows) survives regeneration.
- `docs/HYBRID_ARCHITECTURE.md`: why the workspace *is* the hybrid, what a subtree
  actually costs, and the fact that the decision expires — a library that becomes a
  product stops qualifying the next time `find` runs.
- Tests: 396 -> 421.

## 2026-12-05 — Bug hotline and manifest auto-discovery

Two requests in one round: "can I tell Ultron what the bugs are and have the fix
reach the running app?", and the independent review's demand that the manifest
maintain itself.

- `tools/bugfix.py` + `docs/BUG_HOTLINE.md`: `intake` numbers and redacts a report,
  `brief` writes a self-contained task for an agent with no history, `classify`
  answers "will this need a restart?" using Ultron's own leaf/core rule and runs the
  same parse check Ultron runs on a pull, `close`/`list` keep the record. 44 tests,
  no network, no third-party dependencies.
- `tools/workspace.py sync`: the manifest is now written from evidence — GitHub
  facts keyed to local remotes, staleness at 180 days, human fields preserved.
- Two defects found by running the tools rather than reading them: `gh` answering
  `[]` with exit 0 was about to be recorded as "this account has no repositories"
  (an empty list is now *unknown*, and the owner is read from the remotes); and a
  stripped git porcelain line renamed `actions/x.py` to `ctions/x.py`, which would
  have told the owner every hot fix needed a restart.
- `docs/MONOREPO_REVIEW_GEMINI.md`: the review, what it changed, and where it
  overstated its case (a merge is worse, not impossible).
- Tests: 338 -> 396.

## 2026-12-05 — Independent-review prompt for the monorepo decision

The owner asked for a second opinion from a fresh model with no context. Rather
than summarise the argument (which would hand over the conclusion), the brief
states the situation, the measurements, the three candidate options, the evidence
on both sides, and the conclusion already reached — then asks that model to score
it, attack the reasoning on both sides, and name the conditions that would flip
the verdict.

- `docs/DECISION_PROMPT_MONOREPO.md`: self-contained, copy-paste prompt. Includes
  the 30 repos / ~225 MB inventory, the public/private split, the eight decomposed
  "more control" wants, the three options (full merge, workspace model, hybrid),
  and a required answer format with a confidence number and explicit assumptions.
  It instructs the reviewer not to be agreeable — including about the perspective
  this repository's owner and agent already hold.

## 2026-12-05 — The workspace model: monorepo control without the merge

The owner pushed back on "a merge is a downgrade", and was right that the want
behind it — control over everything in one place — is real. The answer was
incomplete, not wrong: most of that control comes from layout and tooling, not
from shared history.

- `tools/workspace.py`: `manifest` records every project (visibility, owner,
  notes) in a reviewable file; `status` gives one table of branch, uncommitted
  files, drift against the remote, CI, `AGENTS.md` and visibility, with
  `--strict` as a gate; `grep` searches every project at once and says which one
  each hit belongs to. Degrades safely: a non-repo folder, a broken `.git` and a
  corrupt manifest are reported, never fatal.
- `docs/WORKSPACE_UPGRADE.md`: the eight things "more control" means, which one of
  them actually needs a merge, and the path to the dashboard and cross-project
  answers that a merged repo could not do at all.
- `docs/MONOREPO_DECISION.md`: corrected to point at the upgrade version rather
  than implying the idea had no good form.
- Tests: 320 -> 338.

## 2026-12-05 — Capability tracker, channel design, monorepo decision

- `tools/capability_tracker.py`: derives a program's capabilities from its files
  (never a README or hand-kept list), compares snapshots as pure data, and
  narrates removals without inventing causes. Verified on a real Ultron checkout:
  48 capabilities, and a modified copy correctly reported a gain and a removal.
- `docs/AUTO_CHANNEL.md`: the video pipeline, the rule that it may only say what a
  snapshot proves, where it runs for free, and what cannot be automated.
- `docs/MONOREPO_DECISION.md`: measured against 30 repos / ~225 MB — merging is
  rejected on history, visibility, size and blast radius; the workable version
  (dashboard, one standard, capability snapshots) is already partly built.
- Fixed a test of mine that measured the developer's git settings instead of the
  repository: the batch-file check now asks git what a checkout will produce.
- Tests: 306 -> 320.

## 2026-12-05 — Rust port triage tool and plan

- `tools/rust_port_candidates.py`: `scan` classifies every Python function as a
  Rust candidate or not (loops, nesting, arithmetic, call frequency) and marks
  hard blockers (`!`) that cannot be ported around — GUI calls, dynamic lookups,
  async, generators — separately from costs. `time` measures a function for real,
  because static triage must never be the final word on performance.
- Scanning 885 functions in Ultron's `core/` takes ~1 s; the first version took
  118 s because call-site counting was quadratic.
- `docs/RUST_PORT_PLAN.md`: the five-step procedure with a real, measured example,
  including its honest conclusion (the best candidate is not a bottleneck, so do
  not port it), the PyO3 pattern, and why the Python body must stay.
- No Rust was compiled: the sandbox has no toolchain. The Rust shown is marked
  untested rather than presented as working.
- Tests: 293 -> 306.

## 2026-12-05 — Mistake catalogue, repo vetting, Roamies drawing brief

- `docs/MISTAKE_CATALOGUE.md`: 28 mistakes in six classes (instruction handling,
  honesty in reporting, borrowing code, vetting impressive repositories,
  technical work on unfamiliar code, communication). Each row carries *why it
  happens* as well as the action, because the trap is what recurs.
- `docs/REPO_VETTING.md`: a four-question checklist (runs? maintained? licensed?
  checked by anyone?) with a worked example, and where genuinely maintained,
  verifiable knowledge bases live.
- `docs/ULTRON_REVIEW.md` extended: AGPL explained in plain terms, and a scoped
  brief for the on-screen drawing/annotation feature.
- Tests: 290 -> 293, including checks that the catalogue keeps its causes and
  actions.

## 2026-12-05 — Mistake log, guards, and an honest Ultron review

- New `docs/AGENT_MISTAKE_LOG.md`: a real mistake (a parked integration deleted
  because "let's forget X" was read as "remove X"), its root cause, the general
  failure class and the rules that follow. Required reading in `AGENTS.md`.
- `tests/test_agent_rules.py` makes the specific class of mistake fail the build:
  the protected integration must exist, be offered on the command line, be
  documented, and still produce a working package. Verified that it fails when
  the integration is removed.
- New `docs/ULTRON_REVIEW.md`: Ultron's measured state, why harder tests should
  target hardware and failure modes, the AGPL constraint on taking Roamies code,
  and why automatic upstream code import is refused while an upstream *notice*
  is the right pattern.
- Tests: 282 -> 290.

## 2026-12-05 — Windows support for the converter

The owner works on Windows too, so nothing may depend on Linux-only commands.

- New pure-Python `ar` reader (`odp_core/ararchive.py`): listing, reading and
  decompressing `.deb` members without `dpkg-deb` or `ar`. Handles gzip, xz,
  bzip2 and zstd (via the `zstandard` module, `libzstd`, or a `zstd` command).
  Corrupt or truncated archives raise instead of being half-read.
- The analyzer no longer shells out to `ar`/`dpkg-deb`; both remain only as a
  fallback. Extraction no longer needs `dpkg-deb` and is guarded on every
  Python version, not just 3.12+.
- Executable bits are stated explicitly in the archive, because Windows reports
  0644 for every file. Previously a Windows conversion would install a launcher
  that could not run.
- Conversion output is now reproducible: the build timestamp honours
  `SOURCE_DATE_EPOCH`, and is otherwise taken from the clock (so two runs can
  differ only in that field unless you pin it).
- `tools/windows/start-converter.bat` and `docs/WINDOWS.md`.
- DistroBridge: parked, not removed. The owner asked for it to be left out of
  the current conversation, not cancelled. The `wrapper` conversion mode, the
  container walkthrough and the owner guide's container section are all kept and
  tested. (An earlier draft of this change deleted them; that was reverted.)
  The docs now lead with converting and unpacking, and mark the container route
  as "parked, for later".
- Tests: 266 -> 277.

## 2026-12-05 — Fix: the download link in the converter page did not work

- Clicking the download link returned "unauthorized": a browser cannot attach
  the access token to a plain link.
- The page now receives a signed ticket, valid 10 minutes and bound to one
  file. The token is still required to convert.
- The conversion report no longer shows the server's temporary folder path.
- Tests: 263 -> 266.

## 2026-12-05 — Fix: maintainer scripts in modern .deb files were missed

- Current Debian and Ubuntu packages are compressed with zstd. The read-only
  analyzer could not decode those members, so it reported "no maintainer
  scripts" — a false all-clear. It now asks dpkg to read them, and where dpkg is
  missing it says so instead of guessing.
- Tests: 261 -> 263.

## 2026-12-05 — Converter: personal-use quick start

- `odp converter-serve --yes-i-want-this` starts the local UI in one command and
  prints a fresh single-use password; no environment variables needed.
- Non-loopback binds still require an explicit `ODP_CONVERTER_TOKEN`.
- Start-up lines are flushed so the password appears before serving begins.
- Owner decision recorded: converter is for personal, local use only.
- Tests: 259 -> 261.

## 2026-12-05 — Debian-to-Arch converter and self-hosted web UI

- `odp_core.debconvert`: converts a `.deb` into a real Arch package
  (`.pkg.tar.gz` with `.PKGINFO`). Two modes: `payload` (copy files, no depend
  lines invented) and `wrapper` (a one-script package that runs the original
  `.deb` through DistroBridge). Reproducible output, path-traversal and
  absolute-link rejection, Debian maintainer scripts never copied.
- `odp_core.converter_web`: self-hosted drag-and-drop UI, opt-in behind
  `ODP_CONVERTER_ENABLED` + a mandatory bearer token, origin guard, 512 MiB cap,
  content sniffing before parsing, CSP and no-token logging.
- CLI: `odp convert-deb` and `odp converter-serve`.
- `docs/CONVERTER_WEB_APP.md`: honest free-hosting comparison and what the site
  cannot do.
- Tests: 237 -> 259.

## 2026-12-05 — Owner approval delegation, governed promotion, .deb analysis

- **Approval policy (owner decision, ADR 0009).** Merge, deploy, permission and
  security-setting changes no longer require a fresh per-request approval.
  Repository deletion is now `OWNER_RESERVED_ACTIONS`: it is excluded from
  automatic actions in both the policy engine and the durable authorizer, and
  `put_grant` refuses to exempt it.
- **Governed promotion.** New `odp_core.promotion` + `tools/promote.py` decide
  merges from an allowlist (`registry/policy/merge.json`, empty by default), a
  held lease, all checks passing, known mergeability and an unchanged protected
  base revision. "No checks configured" is rejected.
- **Removed workflow bypasses.** All fleet workflows stopped calling
  `gh pr merge --auto`; they open a PR and record why it was not merged. Bare
  `git push --force` became `--force-with-lease`. `tools/check_workflow_safety.py`
  fails CI if either returns.
- **`.deb` analysis.** `tools/analyze_deb.py` reads a Debian package (control
  fields, dependencies, launchers, maintainer scripts) without installing,
  extracting or executing it. `docs/TLAUNCHER_ON_ARCH.md` is the owner walkthrough.
- Tests: 204 -> 237.

## 2026-12-05 — Operational hardening

Correctness and safety fixes plus cross-cutting primitives. See ADR 0008.

- **Lease isolation fix (security/correctness).** `fleet_ops` compared lease
  expiry as caller-local ISO text, so a live lease queried from a non-UTC clock
  could be treated as expired and stolen by a second holder. All lease
  timestamps are now normalised to UTC before storage and comparison.
- **Declared task lifecycle.** Added `state_machine.py` with one transition
  table. Terminal tasks can no longer be revived; caller `allowed` sets only
  narrow the graph. Optimistic-concurrency conflicts still surface as
  `TaskConflict`.
- **Deadline enforcement.** `ExecutionService` now runs adapters through
  `run_with_deadline`, so a hung adapter no longer blocks the worker past the
  task deadline. Cooperative cancellation is honoured.
- **Structured diagnostics.** Added `diagnostics.py`: JSON-per-line events with
  stable `event`/`outcome`/`reason_code`, every string redacted. Not an audit
  ledger.
- **Error taxonomy.** Added `ODPError` subclasses used by one CLI boundary;
  provider, storage, operations and workflow errors now map to a clean exit 2.
- **Configuration wiring.** `Settings.from_env()` is applied by the CLI, so
  `ODP_ENV`/`ODP_LOG_LEVEL` take effect. `odp serve` now passes
  `ODP_SERVER_TOKEN` to the server and reports when it serves without auth.
- **`odp consistency` fix.** The command crashed against the real registry
  schema (it queried a non-existent `resources` table). It now reads the real
  store schemas and raises an actionable error naming missing tables.
- **Portfolio visibility fix.** Local projects were discoverable but invisible
  to `repos-list`/`repos-show`/`context`; lookups now support local display
  names and provider-qualified names, and ambiguous names fail closed with
  candidates.
- **Terminal fix.** `show` and `context` passed a non-existent `--repo` flag
  (and omitted `context --output`), so both commands always failed.
- **Quality gates.** Added ruff static analysis and `tools/check_secrets.py` to
  CI, with a high-confidence redaction label split, and 44 new tests.

## 2026-11-11 — Agent continuity operations

- Added an operating protocol for source-of-truth precedence, session startup and closure, evidence levels, failure investigations, decisions, recovery and stop conditions.
- Added a reusable active-task template with acceptance criteria, implementation map, risks, failed approaches, verification and handoff fields.
- Made continuity maintenance part of mandatory repository agent instructions.
- Updated the startup prompt, continuation context, README, index, handoff and project status.
- Recorded the verified starting SHA and CI evidence without claiming application tests were run.

## 2026-11-11 — Continuation handoff hardening

- Added a canonical continuation context with confirmed product direction, owner expectations, implementation reality, current priority and explicit context-transfer limits.
- Added a copy-ready startup prompt for a new AI coding agent.
- Added a durable work log to preserve handoff-relevant milestones without storing sensitive chat transcripts.
- Linked the continuation artifacts from the README, documentation index, AI handoff and next-agent plan.
- Clarified that historical audit SHAs are not current branch heads.

## 2026-11-11 — Documentation and AI handoff expansion

- Added a documentation index covering product, architecture, security, implementation, operations and decisions.
- Added a clean local setup guide with Windows, Linux and macOS activation instructions.
- Added a CLI reference based on the current argument parser and exit codes.
- Added testing and CI guidance, including test layers, security cases and exact-SHA verification.
- Added a conceptual data model and storage-boundary guide.
- Added an integration development guide with adapter contract, pagination, identity, persistence and test requirements.
- Added a threat model covering assets, trust boundaries, threats, controls and current security gaps.
- Added a main-only development workflow and updated agent instructions.
- Updated the README and AI handoff to route future agents through the new documentation.

## Earlier work

- Strengthened the shared discovery contract with strict provider slugs, deep-copied JSON metadata, bounded warnings, duplicate identity rejection and partial-state consistency checks.
- Added runtime adapter result validation and reusable conformance tests for GitHub and local filesystem adapters.
- Added an AI handoff document with product vision, architecture, security boundaries, exact continuation rules and ordered next steps.
- Updated architecture and implementation status to describe the enforced adapter boundary accurately.
- Added explicit local and GitHub discovery CLI commands. GitHub tokens are read from runtime environment variables, not command arguments.
- Made provider observation batch writes atomic and added protection against placing the local registry inside its scan root.
- Added a shared provider-neutral discovery contract and versioned SQLite registry.
- Added GitHub and local filesystem adapters that produce the same metadata-only observation format.
- Fixed exact-entry-limit handling in local discovery and removed unbounded directory sorting.
- Added registry, adapter and scanner edge-case tests.
- Added bounded, read-only local filesystem discovery. It requires an explicit directory root, skips symbolic links, returns metadata only and reports incomplete scans.
- Enforced a main-only contribution workflow. Routine changes are committed directly to `main`; feature and phase branches are not used.
- Added cross-store consistency checks and explicit operator-verified resolution for interrupted actions.
- Added local operator CLI for SQLite health, backup, backup verification and non-destructive restore.
- Added consistent SQLite online snapshots, versioned manifests, SHA-256 checksums and integrity checks.
- Documented operational and interface boundaries for Phases 6 and 7.


## 2026-11-11 — Central hub product direction

- Defined this repository as the intended central control plane for the owner's repositories and authorised agents.
- Added the central hub model for portfolio identity, project intelligence, agent context packets, scoped grants, task orchestration, multi-repository safety and release acceptance.
- Updated product, architecture, status, handoff, startup and execution documents.
- Clarified that agent access requires separate provider permissions and that the hub must not expose raw credentials.
- No application code or central-hub workflow was implemented in this documentation-only update.


## 2026-11-11 — First usable portfolio MVP workflow

- Added unfiltered read-only GitHub discovery for all repositories visible to the configured identity.
- Kept optional allowlist filtering.
- Added local portfolio list, search, detail and metadata-only context packet CLI commands.
- Added tests for unfiltered discovery and context generation.
- No agent delegation or GitHub write capability was added.


## 2026-11-11 — Bounded portfolio intelligence and proposal workflows

- Added immutable-revision GitHub tree and selected-file inspection with truncated-tree rejection and content budgets.
- Added persistent scan-run history, completeness status, stable-ID rename observations and safe partial-scan behaviour.
- Added source snapshot persistence and evidence-linked context packet generation.
- Added scoped agent grants, expiry, revocation and authenticated owner/agent service facade.
- Added exact-revision task records, bounded local proposal workspaces, proposal digests, owner approval and expiry.
- Added revision rechecks and reconciliation-required state for uncertain provider outcomes.
- Added tests for scan, rename, partial failure, access scope, revocation, task scope, proposal approval, revision conflict, workspace path safety and source inspection.
- No live GitHub scan or production provider write was performed. No hard sandbox or production GitHub write adapter was added.

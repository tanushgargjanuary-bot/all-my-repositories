# Patches to apply to other repos

These patches are prepared and test-verified in the Hub workspace and
applied to their target repo by the owner (or a session attached to that
repo). They are not applied automatically.

## `jarvis-model-context-integration.patch`

**Target:** `tanushgargjanuary-bot/Ultron-Jarvis`
**Status:** APPLIED via PR #112 — squash-merged to `main` as
`1d49117260b9c2902eb23676214be06360f60e13` on 2026-12-27 (branch head
`dae4000`). All required checks passed at merge (linux, windows, fast
offline gate x2, rust test/format/clippy, browser x2; CodeFactor and
Kilo were non-required advisories).
**Base (this patch file):** `main` at `1d49117` (2026-12-27)
**Size:** 35 files, +4,383/−216 — post-merge delta only (see below)

### What the integration did (now on Jarvis `main`)

1. **Real local-model context limits.** Discovery reads each model's
   context length from its .gguf metadata or server listings; unknown
   stays unknown (0), never guessed. Corrupt/truncated files are flagged.
2. **Carry-over fitted to the receiving model.** Small-context local
   models get a small carry-over instead of the old fixed 24,000-char
   block; explicit limits and existing callers behave as before.
3. **Portable safety modules** in `python/ultron_workers/`: bounded
   whole-disk discovery + load verification, between-task model
   switching, low-context budgeting (protected instructions never
   trimmed; overflow asks instead of silently forgetting), a 24-entry
   emergency catalogue, and the safety-gated computer-use loop — each
   with tests, plus the math bug hunter (`tools/math_bug_hunter.py`).

### What this patch file carries now (post-merge delta)

The Hub copies of the vendored workers moved ahead of the merged
branch after PR #112. This file is exactly that remaining delta
(verified per-file against `1d49117`):

- `2cc70a8` bug-first audit: PolicyGate key stripping, NaN fail-closed
  emergency ladder, GGUF kv cap 512→65,536, manifest hardening, FIFO
  scan hang, token-accounting caches (prepare 15.2→8.2 ms / 20k msgs).
- `552df32` computer-use cherry-picks (mid-action interrupt polling,
  `frame_changed`, `step_ms`, single frame digest).
- `5bd0729` ring-reader tests converted pytest→stdlib unittest.
- Mining re-pin (76 literals) and hunter oracle updates.
- `ultron_workers.health_check` + a **RUN HEALTH CHECK** button in
  `ui.py`'s Tools panel (+51 lines): 29 predetermined checks in tiers (critical/standard/info) with
  declared dependencies, parallel waves, per-check timeouts/retries
  and measured evidence: imports, ring round-trip + wrap, disk-space/
  RAM, disk+GGUF scan with verify and selection dry-run, loopback
  servers, audio/camera/GPU/display detection, Jarvis core + PyQt6
  imports, and functional smokes of the emergency ladder, context
  budgeting and the computer-use gate. Runs in a subprocess off the
  UI thread; PASS/FAIL/WARN/SKIP lines typed into the log. Also
  runnable headless with `--json`, `--list`, `--only`, `--compare`
  (baseline diffing) and `--html` reports (exit 1 iff any FAIL). The `ui.py` hunk is syntax-verified
  (`py_compile`) but was not GUI-run where it was written (no Qt stack
  in the sandbox) — smoke-test on launch; `git checkout 1d49117 -- ui.py`
  restores the panel if it misbehaves.
- P1 persistence batching (`custom_jarvis/metacog.py`): the metacog
  ledger no longer rewrites its whole JSON file synchronously on every
  `record_*` call; writes coalesce on a 500 ms trailing timer (2 s
  max-wait cap), flushed on `flush()`/`close()`/exit, timer errors kept
  in `_save_error` and retried dirty. Probe: 200 records 170.8 ms /
  200 writes → 34.4 ms / 1 write, identical reloaded state. The rest
  of the P1–P6 brief was audited without forced changes: P2 repaint is
  already decoupled (sentence-level emit + QTimer-typed log), P3's
  pre-fetch and P5's adaptive router do not exist in this tree, P4's
  warm-up is already async, P6's SQLite is `custom_jarvis/knowledge.py`
  (~1.5 ms per `observe()` here) — see the PR #68 update for evidence.
- Overlooked-depths contract completion (2026-12-27): `proto/` gains
  the blueprint-specified §2.2 `HeartbeatPayload`/`LogPayload` messages
  (additive; existing wire bytes unchanged, canonical vectors 4/4
  byte-identical) with the Python `pb2` regenerated to match;
  `test_proto_roundtrip` converted from pytest-style (unittest collected
  0 tests — CI had never run the parity check) to `unittest.TestCase`;
  a semantics-preserving `strict=False` zip in `model_discovery`;
  hunter loop/lambda lint fixes that keep its 94,696-case oracle green
  unchanged. Hub-side companions: Lean `sorry`s proved, full CI lint +
  the omitted suites wired in — see `docs/OVERLOOKED_PARTS.md`.

- Fractal perfect-implementation batch (2026-12-27,
  `docs/PERFECT_IMPLEMENTATION.md`): `ultron_workers.retry_shapes`
  (error-class retry compiler + cheap-first ordering), protected-set
  invariant checker in `context_manager`, partial-verdict states in
  `health_check`, `Ledger.verify()` self-check in metacog, and
  truncated-key warnings in `key_detect` (recognised prefix +
  implausible length → manual slot, never slotted whole). Hub-only
  companions: `tools/taxonomy_drift.py`, `vacuity_scan.py`,
  `invariant_map.py`, `flake_score.py`, `scan_diff.py`, the
  secret-shape corpus, and groq/xai/anthropic redaction patterns.

- System-level symbolic inference (2026-12-27, `docs/INFERENCE_NEED.md`):
  `ultron_workers.inference` — bounded Horn-rule engine over typed facts
  with proof traces and proved/refuted/unknown/conflicted verdicts, plus
  `assess_need()`: the defined policy for when the LLM/SLM backs up
  (contradiction/ambiguity/coverage-gap/thin-confidence predicates,
  confidence requirements by T0-T4 stakes tier) and when the symbolic
  layer is sufficient with no neural call at all.

Apply from a Jarvis clone at `1d49117` or later:

```text
cd <your Ultron-Jarvis clone>
git apply <hub-checkout>/registry/patches/jarvis-model-context-integration.patch
PYTHONPATH=python:src python -m unittest python.ultron_workers.tests.test_computer_use python.ultron_workers.tests.test_context_manager python.ultron_workers.tests.test_emergencies python.ultron_workers.tests.test_math_bug_hunter python.ultron_workers.tests.test_health_check python.ultron_workers.tests.test_math_invariants python.ultron_workers.tests.test_model_discovery python.ultron_workers.tests.test_ring_reader
python tools/math_bug_hunter.py --scale quick
```

### Verification

- 2026-12-26 (original integration): applied cleanly to fresh Jarvis
  `main` at `a1bc0e7`; detector/carry-over tests, worker suites, the
  59-test invariant suite and hunter quick all passed in the Jarvis
  tree; patched-vs-baseline full-suite counts were identical apart
  from +8 new passing tests.
- 2026-12-27 (this delta): regenerated against merged `main`
  (`1d49117`); `git apply --check` clean on a fresh clone, all 15
  files byte-identical to the Hub after applying; worker suite
  **156 OK (skipped=1)** and hunter quick **PASS** (43,396 cases,
  0 violations, mutants 6/6) inside the applied clone.
- 2026-12-27 (delta + health check): patch regenerated (18 files,
  +1,141/−122); fresh-clone apply clean, `ui.py` compiles, worker
  suite **168 OK (skipped=1)**, hunter quick PASS inside the applied
  clone. Live CLI run on the headless sandbox: 5 pass / 0 fail /
  7 named skips (no audio, camera, GPU or display there), and the
  `jarvis_tree` check PASSes against the real Jarvis tree.
- 2026-12-27 (health check v2): 29 checks; Hub suite **179 OK
  (skipped=1)**, hunter full PASS (94,696/0); delta regenerated
  (18 files, +1,995/−122) and re-verified on a fresh clone (suite +
  hunter quick PASS; CLI vs the real Jarvis tree 19 pass / 0 fail /
  10 skip, exit 0; full 29-check run 0.11s wall on the sandbox).
- 2026-12-27 (P1): in a Jarvis clone — metacog suites 76 OK (incl. 2 new
  batching tests), `fast_verify` PASS 12/12, `test_provider_schema`
  18 passed, core unittest list 42 OK, `verify.py` 3,135 tests with
  only sandbox env-import failures (PyQt6/libGL, playwright,
  google-genai absent here; the single assertion failure is the
  PyQt6-import subprocess test). Re-verified after regenerating this
  patch on a fresh clone (metacog 76 OK, workers 179 OK, hunter quick
  PASS, fast gate PASS).
- 2026-12-27 (paste-any-key): `providers/key_detect.py` — one setup
  field for every machine: paste any API key, the platform is
  recognised from the key's format (offline, no probe call), selected
  in the service combo with its address filled, and the key placed in
  that platform's field. Gemini → Live-brain field; distinctive
  prefixes (Groq `gsk_`, OpenRouter, xAI, Cerebras, OpenAI project)
  certain; shared shapes (DeepSeek `sk-`+hex, Together 64-hex,
  MiniMax JWT) likely; bare 32-hex ambiguous (Mistral vs ElevenLabs
  voice) and never guessed; Anthropic/Hugging Face detected but
  reported as no-preset-here instead of mis-slotted. Potato-PC route:
  a cloud key needs no local model download to run. Tests: detector
  14 OK; overlay Qt glue test (runs where Qt loads); fresh-clone
  verify — clean apply, `fast_verify` 12/12, hunter quick PASS
  43,396/0, health+proto 26 OK, metacog 76 OK.
- 2026-12-27 (overlooked depths): patch regenerated (25 files,
  +2,188/−154 vs `1d49117`) and fresh-clone verified — clean apply,
  workers suite 182 OK (skipped=1, now incl. 3 proto-parity tests),
  metacog 76 OK, hunter quick PASS 43,396/0, `fast_verify` PASS 12/12.
  Hub side: 598 tests OK (skipped=7), hunter full PASS 94,696/0,
  Ruff F/E9/B clean tree-wide.
- 2026-12-27 (fractal perfect batch): patch regenerated (33 files,
  +3,326/−155 vs `1d49117`); fresh-clone apply clean — `fast_verify`
  PASS 12/12 (432 files parsed), metacog + ledger-self-check +
  detector 99 tests OK, workers enumeration exit 0, hunter quick PASS
  43,396/0 (mined constants still 76). Hub side: vacuity self-scan
  clean, secret gate clean over 1,470 files; taxonomy drift reported
  as 10 breaking / 5 warning / 7 info by design (the detector names
  it; reconciling proto vs SQL vocabularies is an owner design call).
- 2026-12-27 (symbolic inference): patch regenerated (35 files,
  +3,943/−155 vs `1d49117`); fresh-clone apply clean — `fast_verify`
  PASS 12/12 (434 files), workers 223 OK (skipped=1, incl. 17 new
  inference tests), hunter quick PASS 43,396/0. Hub side: root suite
  638 OK (skipped=7), Ruff clean, self-scans clean.
- 2026-12-27 (regressive audit): `docs/REGRESSION_AUDIT.md` audits the
  whole deterministic layer — no objective regressions (Hub 639 OK,
  workers 228 OK, hunter constants unchanged), 6 defects found by
  adversarial probing and fixed (inference join perf 18.5s→0.28s on a
  400-hop chain, absent-critical health verdicts, chronic INFO warn,
  truncated-reason honesty, HTTP-status retry aliases, taxonomy
  warning grouping). Patch regenerated (35 files, +4,107/−155);
  fresh-clone verified: fast_verify PASS 12/12, workers 228 OK,
  hunter quick PASS 43,396/0.
- 2026-12-27 (post-audit hardening): tier labels now fail closed
  (`parse_tier_label` / `assess_need_for_tier_label`); stated confidence
  can be calibrated against measured reliability buckets, including
  the metacog ledger shape (`apply_calibration`, receipt carries raw +
  calibrated values); `summarize_needs()` meters escalation rates; the
  audit fuzz is now a permanent seeded test with a tightened deep-chain
  step bound. Patch regenerated (35 files, +4,384/−155 vs `1d49117`);
  fresh-clone verified: fast_verify PASS 12/12, workers 238 OK
  (skipped=1), hunter quick PASS 43,396/0. Hub root 639 OK (skipped=7).
- 2026-12-25 (excess-code refactor): `python/ultron_workers/echo.py` no
  longer carries its own copy of `RingWriter` — it imports the identical
  implementation from `ultron_workers.base`. No other patch file changed.
  Patch regenerated (35 files, +4,383/−216 vs `1d49117`); fresh-clone
  verified: fast_verify PASS 12/12, workers 238 OK (skipped=1), hunter
  quick PASS 43,396/0.
- Arena's per-repository token can read `Ultron-Jarvis` but cannot write
  to it — measured 2026-12-25: HTTPS push and REST ref creation both
  return 403 despite repo metadata showing `push: true` (that field is
  the account role, not the token grant). The owner applies/pushes
  deltas from their own checkout/Codespace; see
  `docs/ULTRON_JARVIS_DELIVERY.md` for the full measured loop.

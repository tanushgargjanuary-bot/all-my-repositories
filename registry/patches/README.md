# Patches to apply to other repos

These patches are prepared and test-verified in the Hub workspace and
applied to their target repo by the owner (or a session attached to that
repo). They are not applied automatically.

## `jarvis-model-context-integration.patch`

**Target:** `tanushgargjanuary-bot/Ultron-Jarvis`
**Base:** `main` at `a1bc0e7bbf1261e8e8ae511a642693a6cf2486db` (2026-12-26)
**Size:** 16 files, ~6,611 insertions (incl. `tools/math_bug_hunter.py` v2 and a refreshed `README.md`)

### What it does (plain English)

Jarvis gains three things it did not have:

1. **It records each local model's real context limit** — read from the
   model file itself (.gguf metadata) or from server listings that expose
   it. Unknown stays unknown (0), never guessed. Corrupt/truncated model
   files are flagged instead of being listed as healthy.
2. **Conversation carry-over fits the receiving model.** Small-context
   local models get a small carry-over instead of the old fixed
   24,000-character block that could overflow them. Existing callers and
   explicit limits behave exactly as before.
3. **Portable safety modules** land in `python/ultron_workers/` (same
   layout as the Hub): local-model discovery with bounded whole-disk
   scan and load verification, between-task model switching, low-context
   budgeting (protected instructions are never trimmed; overflow asks
   instead of silently forgetting), a 24-entry emergency catalogue, and
   the safety-gated computer-use loop — each with tests.

The local-model inventory output now also shows context size (and flags
possibly-corrupt files).

### Apply

```text
cd <your Ultron-Jarvis clone>
git apply registry/patches/jarvis-model-context-integration.patch
# if your clone has moved on and the patch no longer applies cleanly:
git apply --reject ...  # resolve by hand, or ask for a rebase of the patch
```

Better once this patch file lives inside the Jarvis clone's reach; from
the Hub checkout use its full path.

### Verification (2026-12-26, sandbox)

- Patch applies cleanly (`git apply --check`) to a fresh clone of Jarvis
  `main` at the base commit above; 21 detector/carry-over tests pass
  after applying, including 8 new ones in `tests/test_local_context_support.py`.
- Existing Jarvis local-fallback and Gemini-fallback tests pass
  (36 tests); `tests/test_local_model` fails to *import* in the sandbox
  (`requests` missing) — identical failure on the unmodified baseline,
  pre-existing, unrelated.
- The four worker test files (65 tests) pass inside the Jarvis tree.
- The mathematical invariant suite (59 tests,
  `python/ultron_workers/tests/test_math_invariants.py`, spec in Hub
  `docs/ULTRON_MATH_INVARIANTS.md`) passes inside the Jarvis tree and ships
  with this patch. It caught 8 bugs in the Jun-2026 modules; the fixes are
  included in this regenerated patch (GGUF recursion crash, over-budget
  `ok_to_send`, contentless summary shells, kept-turn popping, rounded
  size-cap, unknown-kind gate allow, unhashable-field `TypeError`, hint
  `inf`/`True` crash — the last two also fixed in Jarvis's own
  `core/local_detector.py` copy).
- The **math bug hunter** (`tools/math_bug_hunter.py`, spec:
  `docs/MATH_BUG_HUNTER.md` in Hub) ships with this patch: AST-mined
  constants, covering arrays, state-graph exploration, 53k-case full runs,
  mutant self-test 6/6. It additionally caught a raising approver crashing
  sessions and gate `TypeError` on unhashable categories — both fixes are
  in this patch. Verified inside a fresh Jarvis clone after applying:
  hunter quick PASS (42,014 cases) plus the suites above.
- Full Jarvis suite was **not** run in the sandbox (no Qt/audio stack);
  run its `verify` workflow after applying.

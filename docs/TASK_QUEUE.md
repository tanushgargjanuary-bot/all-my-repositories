# TASK_QUEUE.md

Deferred work. Each item is captured with enough context that a future session can
pick it up cold. Nothing here is in progress.

**Format:** `TQ-n` — status — one-line summary. Details below each ID.

| ID | Status | Summary |
|---|---|---|
| TQ-1 | OPEN | Measure the discovery/inspection wins on a large real account (needs >1 page of repos) |
| TQ-2 | OPEN | `tests/test_blueprint_contracts.py` has never been run against v1.4.2 |

---

## TQ-1 — OPEN — Measure on a large real account

**Why it is open.** All performance figures for the 12-page / 1,200-repository case are
from a **simulation** with a fixed 200 ms latency. The live account
(`tanushgargjanuary-bot`) has **30 repositories**, which fits on one page
(`per_page=100`), so pagination, `rel="last"` planning, and multi-wave concurrency were
never exercised against the real API.

**What was measured live** (at `f5dae07`): a single-page discovery, and a 29-file
inspection going 1356 ms → 309 ms warm with 29 file fetches collapsing to 1 request.
That part is real.

**What was not:** everything about multi-page behaviour.

**Why deferred.** Not a correctness risk — the simulated case has 18 tests asserting
byte-identical output against the serial path. It is a *confidence* gap: the headline
"3.9× cold / 24.9× warm" numbers are unverified against real paginated data.

**To close it.** Produce an account or a token with >400 visible repositories, then:

```bash
odp discover-github --db /tmp/big.sqlite3 --jobs 8 --max-pages 20
odp discover-github --db /tmp/big.sqlite3 --jobs 8 --max-pages 20   # warm
```

Record wall time, `pages`, and request counts from `client.stats` for both runs, and
compare against the simulated predictions. If the real ratio is materially lower than
3.9×/24.9×, say so plainly rather than adjusting the claim.

**Files:** `src/odp_core/github_discovery.py`, `src/odp_core/provider_registry.py`.

---

## TQ-2 — OPEN — Run the blueprint contract test against v1.4.2

**Why it matters.** `tests/test_blueprint_contracts.py` asserts that the blueprint and
the `TASKS/` files agree. v1.4.2 changed §2.5 (worker declaration order:
`voice, memory, a11y, cdp, subos`) and §5.3 gate 8. **This test has not been run since
those edits.** It may assert the old §2.5 order and fail.

**Status at `f5dae07`:** the file exists in the tree (it arrived in the upstream pull)
but was never executed against v1.4.2.

**Why deferred.** Out of scope for the performance session that was running, and
flagged at the time rather than silently skipped.

**To close it:**

```bash
PYTHONPATH=src python3 -m unittest tests.test_blueprint_contracts -v
```

If it fails, the failure is data, not a reason to edit the test: a mismatch means
either v1.4.2's §2.5 reordering was not carried into `TASKS/009`, or the test encodes
the pre-v1.4.2 contract. Decide which before changing either.

**Files:** `tests/test_blueprint_contracts.py`, `TASKS/009_supervisor_restart.md`,
`docs/BLUEPRINT.v1.4.2.md`.

---

## Closed

*(none yet)*

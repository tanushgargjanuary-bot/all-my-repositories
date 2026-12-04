# Active Task Record

## Identity
- **Task ID:** portfolio-consistency-audit
- **Title:** Extend read-only consistency checks to the portfolio workflow store
- **Status:** Complete — CI verified
- **Started:** 2026-12-04
- **Completed:** 2026-12-04
- **Authoritative branch:** main
- **Verified implementation SHA:** `fe8e507b2269338db26231b464a9c69872463e08`

## Outcome
Added an optional `odp consistency --workflow-db` path. It checks workflow grants, task target resource IDs, source snapshots, scan items and proposal base revisions against the provider-neutral registry. The checker is read-only and reports drift; it never repairs or deletes records. The original four-store invocation remains compatible.

## Acceptance criteria
- [x] Existing four-store consistency command remains compatible.
- [x] Optional portfolio workflow database is checked read-only.
- [x] Missing resource references and invalid task/proposal relationships are reported.
- [x] Malformed task target JSON is reported without crashing.
- [x] README and CLI reference document the optional workflow database.
- [x] CI passes on the exact implementation SHA.

## Verification
| Check | Result |
|---|---|
| Python 3.11 | Passed — 142 tests |
| Python 3.12 | Passed — 142 tests |
| CLI smoke test | Passed in both jobs |
| CI run | [47304874963](https://github.com/tanushgargjanuary-bot/all-my-repositories/actions/runs/47304874963) |
| Final implementation SHA | `fe8e507b2269338db26231b464a9c69872463e08` |
| Live multi-store production data | Not tested; synthetic SQLite fixtures only |

## Limitations
- This audit surfaces cross-store drift; it does not unify task ownership or migrate records.
- Portfolio workflow tasks remain separate from execution tasks in OrchestrationStore.
- The portfolio task budget is stored as planning metadata; actual usage is not enforced by that workflow.
- No automatic repair, merge, permission change or provider write occurs.

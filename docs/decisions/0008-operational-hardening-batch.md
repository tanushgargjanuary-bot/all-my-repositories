# ADR 0008: Operational hardening — state machine, deadlines, diagnostics

- Status: Accepted
- Date: 2026-12-05

## Context

An audit of the local implementation found several gaps that were cheap to close
and expensive to leave open:

1. **Undeclared task lifecycle.** Legal task transitions were expressed as ad-hoc
   `set` literals at each call site. Nothing prevented reviving a terminal task,
   and the aggregate graph could not be reviewed or tested as a whole.
2. **Unbounded adapter calls.** `ExecutionService` checked the clock before and
   after `adapter.execute`, so a hung adapter could block the worker past the
   task deadline.
3. **Lease expiry used local wall-clock text.** `fleet_ops` compared ISO strings
   that were serialised with each caller's UTC offset. A lease acquired in UTC
   and queried from a `+14:00` clock was treated as expired early, letting a
   second agent steal a live lease. Lease isolation is an agentic-safety control,
   so this was a correctness and isolation defect, not cosmetic.
4. **No operational diagnostics.** There was no structured event log. Failures
   surfaced as prose on stderr with no stable `event`/`reason_code` to alert on.
5. **Inconsistent error taxonomy.** Provider, storage and workflow modules
   raised unrelated `Exception`/`RuntimeError` subclasses, so the CLI could not
   map expected failures to a stable exit code.
6. **Dead configuration.** `Settings.from_env()` was implemented and tested but
   never called, so `ODP_ENV`, `ODP_LOG_LEVEL` and the task limits had no
   runtime effect. `odp serve` also ignored `ODP_SERVER_TOKEN` when invoked via
   the CLI, silently disabling bearer auth.

## Decision

Adopt six deliberately small primitives rather than a framework:

- `state_machine.py` — one declared transition table; denials happen before any
  write. Caller-declared `allowed` sets remain, but can only narrow the graph.
- `timeouts.py` — `run_with_deadline` runs one callable on a daemon thread and
  returns control at the deadline or on a cancellation event.
- `diagnostics.py` — one JSON-per-line logger (`odp`) with stable
  `event`/`outcome`/`reason_code` fields, and redaction of every emitted string.
- `errors.py` — an `ODPError` root with provider, storage, operations and
  workflow subclasses, used by a single CLI boundary with exit code 2.
- `fleet_ops` — all lease timestamps are normalised to UTC before storage and
  comparison.
- A **high-confidence** redaction label set that separates runtime redaction
  (broad) from the commit gate (narrow), plus `tools/check_secrets.py` and a
  `Settings`-driven logging configuration in the CLI.

## Alternatives considered

- **Full workflow engine / actor framework.** Rejected: one SQLite-backed task
  store does not justify the operational surface.
- **Process-based sandbox for adapters.** Deferred, not rejected. It is the only
  way to get hard isolation, but it changes the adapter contract and needs a
  message protocol, resource limits and a supervision story.
- **OpenTelemetry / metrics exporter.** Rejected for now: there is no collector
  in the deployment and no measured need. Structured logs are sufficient and
  can be shipped later.
- **Killing threads on timeout.** Impossible safely in CPython. Documented as a
  limitation instead of pretending isolation exists.
- **Failing CI on any `generic-assignment` match.** Rejected as too noisy; it
  matches ordinary source text.

## Consequences

Benefits:
- Terminal tasks cannot be revived; illegal transitions are explicit errors.
- A stuck adapter no longer pins the executing thread past the deadline.
- Lease isolation no longer depends on the caller's timezone.
- Failures produce greppable, secret-safe events and stable exit codes.
- `ODP_LOG_LEVEL`/`ODP_ENV` and `ODP_SERVER_TOKEN` now actually apply.

Costs and limits:
- `run_with_deadline` frees the *caller*, not the worker thread; adapters must
  still set socket timeouts. This is cooperative timeout, not isolation.
- Logs are diagnostic, not a tamper-proof audit ledger. The hash-chained
  security stores remain authoritative.
- Timezone normalisation applies to `fleet_ops` leases; other stores already
  normalised to UTC via `_utc_iso`/`_time` helpers.

## Security impact

No new permissions or provider writes. The secret gate and log redaction reduce
the chance of leaking a credential into logs or commits. The lease fix restores
the intended single-holder invariant. No control was weakened.

## Revisit when

- A real deployment needs hard adapter isolation (introduce a worker process).
- Metrics/alerts become a requirement (add an exporter on top of the events).
- A second writer must coordinate across hosts (SQLite single-host limits apply).

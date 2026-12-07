# Prototype blockers

Findings from prototype work that are **blueprint defects**, not reference-implementation bugs.
Nothing here was fixed in `docs/BLUEPRINT.v1.4.1.md` (frozen). Nothing here blocks `TASKS/001`.

---

## PB-1 — OPEN — `HISTORICAL` cannot return `PURGED`, but §5.3 gate 8 says it does

**Severity:** internal contradiction in v1.4.1. Documentation-level today; it becomes a
**failing Phase 3 gate** the moment gate 8 is implemented as written.

**Evidence** [VERIFIED, both quoted from `docs/BLUEPRINT.v1.4.1.md`]:

§2.6.1 defines the filter exhaustively:

> `HISTORICAL`: filter `state IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED')`, ordered by
> `tx_from` descending.

§5.3 gate 8 requires the opposite for one state:

> `CURRENT` query never returns `ARCHIVED` or `PURGED`; `HISTORICAL` query returns them
> ordered by `tx_from`.

"returns **them**" — the antecedent is "`ARCHIVED` or `PURGED`". `PURGED` is not in §2.6.1's
`IN` list, so an implementation that follows §2.6.1 **necessarily fails gate 8**.

**Measured** (`gates/phase3/gate_p3_8_current_vs_historical.py`, mixed-state dataset of 8 rows):

```
CURRENT      3 rows  states=['ACTIVE']
HISTORICAL   7 rows  states=['ACTIVE','ARCHIVED','EXPIRED','SUPERSEDED']
matches §2.6.1 filter=True, matches §5.3 gate 8 wording=False
```

**Which side is right?** Not decidable from the document; both readings have support.

* *For §2.6.1 (exclude PURGED)*: §2.6.3 makes `PURGED` mean "the ciphertext is
  unrecoverable and the bytes are gone". A `HISTORICAL` query returning a `PURGED` row returns
  a tombstone — a `proposition_hash` and nothing else. That is consistent with "tombstone hash
  queryable" (gate 5), but it is not a belief.
* *For gate 8 (include PURGED)*: an audit trail that silently drops `PURGED` rows cannot
  answer "was this belief ever deleted?", which is the first question a crypto-shred audit
  asks. Gate 5's whole point is that the tombstone remains queryable.

**Resolution options for the human** (v2.0, not v1.4.2):

1. **Amend §2.6.1** to `IN ('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED','PURGED')`. Gate 8
   then passes as written; `PURGED` rows are queryable tombstones. *(Recommended: smallest
   change, satisfies both gates, keeps the audit ask answerable.)*
2. **Amend §5.3 gate 8** to drop `PURGED` from the `HISTORICAL` half, leaving only
   "`CURRENT` never returns `ARCHIVED` or `PURGED`". *(Then tombstones are reachable only by
   `proposition_hash`, which §2.6.1 already allows for `SUPERSEDED` resurrection — the same
   pattern extended to `PURGED`.)*
3. Leave both and add a third query intent. Rejected here: it widens the API surface for a
   one-word ambiguity.

**Not logged as an interrupt-halt** because the task's freeze rules forbid touching the
blueprint, and the defect does not block `TASKS/001–015` (Phase 3 work is unscheduled). The
gate reports PASS on behaviour with `blueprint_contradiction: true` in its JSON so the defect
cannot be lost.

---

## PB-2 — OPEN — §4.3 contains no `file.*` permit

Carried from the prior session (`FINDINGS_v3.md` §2 item 3, §6). Restated here because a
Phase 3 gate depends on the same bundle: gate 2 asserts an investigation is denied for
`~/.ssh`, which requires the credential-path forbid to be the *reason* — and with no
`file.*` permit at all, every `file.*` it is denied for the trivial reason "no permit
matches". The forbid is load-bearing only if a permit would otherwise have allowed the read.

The reference impl adds `permit-file-home` (scoped to `/home/`, `user-typed`/`local-file`) to
make the forbid testable. Whether §4.3 should contain it is a blueprint decision.

---

## Closed

| ID | Defect | Resolution |
|---|---|---|
| — | `DENY_`/`DENIAL_` prefix typo | reference-impl bug, fixed in P10; v1.4.1's codes were correct |
| — | nonce store not rehydrated on boot | reference-impl bug, fixed in P10 |

---

## PB-3 — OPEN — `rest_for_one` on `a11y` restarts `memory`, contradicting §5.2 gate 6

**Severity:** internal contradiction in v1.4.1. **Fails Phase 2 gate 6 as written.**

**Evidence** [VERIFIED, both quoted from `docs/BLUEPRINT.v1.4.1.md`]:

§2.5 declares the children in this TOML order — **voice, a11y, cdp, subos, memory** — and
defines the strategy:

> `one_for_one` restarts only the failed child. `rest_for_one` restarts the failed child and
> **every child declared after it**.

§5.2 gate 6 asserts the opposite outcome:

> `a11y` worker kill → `rest_for_one` restart **does not kill** memory worker.

`a11y` is declared second of five; `memory` fifth. Under the stated rule the restart set is
`{a11y, cdp, subos, memory}`.

**Measured** (`gates/phase2/gate_p2_6_a11y_kill_isolated.py`, five real child processes, real
`SIGKILL`):

```
restarted by policy = ['a11y', 'cdp', 'subos', 'memory']
a11y   1788 -> 1792
memory 1791 -> 1795   survived=False
```

**Which side is right? Not decidable from the document.**

* *For the gate (isolate memory)*: `a11y` is the AT-SPI2 reader — the least trusted, most
  crash-prone worker (it parses a hostile accessibility tree, §4.7). `memory` holds the belief
  store and is `one_for_one` precisely because it is meant to be durable. Coupling a fuzzing
  surface to the durable store is the coupling `rest_for_one` is usually used to *avoid*.
* *For the TOML order (memory restarts)*: `rest_for_one` is chosen for `a11y` and `cdp`
  deliberately — they are the two workers that hold external session state (a11y's AT-SPI2
  registration, cdp's browser context). Anything that *reads* that session state must be
  restarted with it or it will hold a stale handle. `memory` reads a11y-derived evidence, so
  restarting it after a11y is arguably the *point*.

**Resolution options for the human** (v2.0, not v1.4.2):

1. **Move `memory` above `a11y`** in the §2.5 TOML (order: memory, voice, a11y, cdp, subos).
   Gate 6 then passes unchanged and `rest_for_one` still couples a11y↔cdp↔subos.
   *(Recommended: one line, preserves both the strategy and the gate.)*
2. **Split the group**: keep `rest_for_one` for a11y→cdp→subos, give `memory` its own
   `rest_for_one` group ordered first. Equivalent to (1) with more machinery.
3. **Amend gate 6** to "a11y restart does not kill the *voice* worker" (declared before a11y,
   so genuinely unaffected). Honest under the TOML order, but silently drops the durability
   claim the gate was written to protect.

**Note.** Option 1 is the only one where the gate keeps its original meaning. Options 2 and 3
change what is being asserted, which is exactly what run-10 constraint 11 forbids doing to a
gate.

# LOOP_CLOSED.md — ULTRON audit loop closure

**Date:** 2026-12-05. **Blueprint:** v1.4.2 (final). **Status:** the audit loop is closed.

Claims are labelled `[VERIFIED]` (measured this session), `[REPORTED]` (stated by an upstream
artifact, not re-measured), `[INFERRED]` (reasoned), `[SPECULATIVE]` (not established).

---

## §1 What's frozen

| Artifact | Version | State |
|---|---|---|
| `docs/BLUEPRINT.v1.4.2.md` | **v1.4.2** | **FINAL** — sha256 `5fabb6d48807fd757da591f16154ce409c3d3f332002d6629afce7359c1ad9fc` [VERIFIED] |
| `docs/BLUEPRINT.v1.4.1.md` | v1.4.1 | superseded, unmodified — `352741f503f4e7e620d3341c42f6aa3542eafb9aa3403a195a7ee05a64086970` [VERIFIED] |
| `TASKS/*.md` | 17 files | frozen; hashes recorded in §7 |
| Earlier blueprints (v1.0–v1.4) | — | untouched, unmodified [VERIFIED] |

**v1.4.2 is final.** There is no v1.4.3 and no v1.5 draft. v1.4.2 differs from v1.4.1 in exactly
the D8, D9 and D10 regions and nowhere else [VERIFIED by diff]; §0–§8 remain 9 sections [VERIFIED].

D10's own instruction was to add a row reading
`| 1.4.2 | patch | D8 (PB-1), D9 (PB-3), D10 (checkpoint DEFER) |`. That row is present with a
shortened *Change* cell and a filled-in *Reason* cell, because D9 changes a **contract** (§2.5
declaration order) rather than correcting a typo, and a frozen document should say why
[VERIFIED].

## §2 Two contradictions resolved

Both were found by run 10's gate oracles, not by reading the blueprint (`BLOCKERS.md` PB-1,
PB-3). Neither was an implementation defect.

### PB-1 → D8 (§5.3 gate 8)

**The contradiction.** §2.6.1 restricts `HISTORICAL` to
`('ACTIVE','SUPERSEDED','EXPIRED','ARCHIVED')`. §5.3 gate 8 said `HISTORICAL` "returns them",
where "them" = `ARCHIVED` **or `PURGED`**. An implementation following §2.6.1 necessarily failed
gate 8 [VERIFIED, measured as 7 HISTORICAL rows containing no `PURGED`].

**The decision.** §2.6.1 was right; gate 8's premise was wrong. **The schema is unchanged.**
Gate 8 now reads: `HISTORICAL` returns `ACTIVE`, `SUPERSEDED`, `EXPIRED`, `ARCHIVED` ordered by
`tx_from` descending; `PURGED` beliefs are never returned by any query.

**Why the schema side won.** A purged belief has no content — the ciphertext is zeroed and
`crypto_key_id` is NULL (§2.6.3). Returning a tombstone to a historical query serves nothing.
The audit question "was this ever deleted" is answered by `belief_audit`, which is never
deleted, not by a `HISTORICAL` read path. Gate 5's tombstone-queryable requirement is
unaffected: the tombstone remains reachable by `proposition_hash`.

**`CURRENT` was preserved.** Gate 8's original `CURRENT` clause ("never returns `ARCHIVED` or
`PURGED`") is untouched — D8's replacement text covered only the `HISTORICAL` half. Deleting
the `CURRENT` half would have silently removed a requirement from a frozen gate [INFERRED risk,
avoided].

### PB-3 → D9 (§2.5 declaration order)

**The contradiction.** §2.5 declared children `voice, a11y, cdp, subos, memory` and defined
`rest_for_one` as "the failed child and every child declared after it". §5.2 gate 6 required
killing `a11y` to leave `memory` running. `a11y` was second of five and `memory` fifth, so the
stated rule restarted `memory` [VERIFIED with five real child processes: restart set
`{a11y, cdp, subos, memory}`, memory pid 1847 → 1851].

**The decision.** Gate 6's premise was right; §2.5's order was wrong. Declaration order is now
**`voice, memory, a11y, cdp, subos`** [VERIFIED in the TOML]. `memory` is declared second, so
`rest_for_one` on `a11y`, `cdp` or `subos` cannot restart it. `a11y → cdp → subos` remain
coupled, which was the original intent (all three hold external session state).

**A note on the fix being a contract change.** Reordering the TOML looks cosmetic and is not.
`rest_for_one` semantics make declaration order load-bearing, so the document now says so
explicitly in prose. That sentence is what stops a future contributor from "tidying" the order
back and silently re-breaking gate 6 [INFERRED].

**Moved block integrity.** The `# ptrace is granted to this worker…` comment belongs to
`subos`, not `memory`. The whole `subos` block including its comment was moved as a unit
[VERIFIED].

## §3 One nomination deferred

### D10 — checkpointing: **DEFER**

**Recorded in v1.4.2 §6.1.** Split-model memory ships with **full replay**. The 187 ms p99 at
100k events is accepted as the cost of correctness [REPORTED, `FINDINGS_v3.md` §2].

**Revisit only on:** (a) a measured Phase 3 gate 4 failure — currently 1.57 ms p99, passing
[VERIFIED, run 10], or (b) real-workload evidence that the fold's state grows faster than its
log.

**Why DEFER and not ADOPT.** Run 9 nominated ADOPT on a 25.9 ms p99 figure. Run 10 re-measured
with snapshot load cost included and got **93.11 ms p99** — slower than the full fold's 84.51 ms
[VERIFIED]. The earlier figure was measured against a live table and paid no load cost. The
correctness case survives (bit-for-bit, 0 mismatches over 211 probes); the performance case does
not [VERIFIED, `FINDINGS_v4.md` §4.2].

### §3.1 Deferred to implementation

Per constraint 9, anything not resolved this session is recorded here rather than halting or
producing a v1.4.3.

- **PB-2 — §4.3 contains no `file.*` permit.** Still open [VERIFIED]. **Deferred to
  implementation:** the reference implementation adds a scoped `permit-file-home` so the
  credential-path forbid is testable (without some `file.*` permit, every `file.read` denies for
  the trivial reason "no permit matches", which makes Phase 1 gate 4 and Phase 3 gate 2
  vacuous). Whether §4.3 *should* contain one is a v2.0 question. This was **not** decidable from
  D8/D9/D10 and no human decision covers it, so v1.4.2 does not touch it.
- **`bald_pending REAL` cannot hold ns timestamps** (`1.7e18 > 2^53`) [VERIFIED]. Still present
  in the reference schema. Deferred to implementation: use `bald_pending_ns INTEGER`.

Neither is a third *contradiction*; both are known gaps with known workarounds.

## §4 What is NOT done

Stated plainly so the closure is not mistaken for completion.

- **No Rust code exists.** `crates/`, `python/`, `migrations/`, `tests/phase1/` are all absent
  from the checkout [VERIFIED]. Every gate verdict in runs 9–10 came from a **Python reference
  oracle**, not from the system being built.
- **No host with `cargo` exists.** `cargo`, `rustc`, `protoc`, `clang`, `lean` and `bpftime` are
  all absent from this sandbox [VERIFIED]. No toolchain installation was attempted, by
  constraint.
- **No spikes S1–S4 have been run.** S0 is proven in C but needs Rust re-verification. S1, S2, S3
  are unrun [REPORTED, v1.4.2 §6].
- **The host does not meet R1.** This sandbox reports Landlock **ABI 2**; R1 requires ≥ 4
  [VERIFIED]. Phase 4 work cannot start here.
- **Phases 2, 3 and 4 have no implementation**, and Phase 2 gates 1, 2, 4 and 5 have never been
  executed anywhere — they require real CDP, Gamescope and an accessibility tree [VERIFIED,
  `GATE_RESULTS_P2.json`].
- **`tests/test_blueprint_contracts.py` has not been re-run** against v1.4.2. D9 changed a
  contract that file may assert [SPECULATIVE that it does; not checked, not in scope].

## §5 Exit condition

**The loop closes here.**

- **No further audit.** Runs 1–10 and the v1.1 → v1.4.2 chain are closed. No run 11 is
  commissioned by this document.
- **No v1.4.3.** v1.4.2 is final. The blueprint will not be revised again in this style.
- **Any new finding is a code bug.** It gets fixed in code and documented with a `§7` changelog
  row in a future patch. It does not reopen the document.

This mirrors the standing ruling already in force: *"every bug you find is a code bug. Fix it in
code… The document is frozen; the code is now the source of truth."*

**The one exception, carried forward honestly:** a finding that shows a *contract* is
self-contradictory — as PB-1 and PB-3 did — cannot be fixed in code, because the code has to
pick a side and both sides are written down. D8 and D9 were the last two of those. If a third
appears, §3.1 is where it goes, and it is resolved by human decision at implementation time,
not by another blueprint revision.

## §6 Next

1. **Provision a host meeting `PREREQUISITES.md` R1–R6.** R1 (kernel ≥ 6.7, Landlock ABI ≥ 4) is
   the hard blocker: this host is ABI 2 [VERIFIED]. R2 (Yama `ptrace_scope ∈ {1,2}`) and R3–R4
   (seccomp `ADDFD` + listener) are also required before Phase 1 gates 12–13.
2. **Run S0** in Rust — proven in C, needs re-verification against the actual `seccomp`
   crate. Then **S1–S4**.
3. **Start `TASKS/001`** against the P10 reference oracle, which now covers 21 of 29 gates
   across Phases 1–3 [VERIFIED, `FINDINGS_v4.md` §5].

The oracle exists before the Rust does. That was the point of the last two runs.

---

## §7 Appendix — TASKS/ hashes at closure

Pre-change baseline `sha256sum TASKS/*.md | md5sum` = `581ab5b4b9212c851702768a35e6d745`
(17 files) [VERIFIED, matches the declared baseline].

Changed by this session: **`TASKS/009_supervisor_restart.md`** only.
Unchanged: the other **16** files.

Post-change aggregate = `37a745c9f189a1e07e0a47f12e2b150a` [VERIFIED].

`TASKS/013_provenance_gate.md` was **not** edited: it cites §5.1 gate 4 and contains no `gate 8`,
`PURGED`, `HISTORICAL` or `§5.3` reference [VERIFIED]. No TASKS file covers §5.3 gate 8 at all —
D8 therefore needs no TASKS cross-reference, and D9 needs exactly one (009). `TASKS/004`'s
`state CHECK admitting PURGED` was left alone, because D8 changes no schema [VERIFIED].

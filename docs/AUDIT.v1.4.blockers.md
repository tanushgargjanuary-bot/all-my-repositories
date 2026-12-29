# AUDIT v1.4 — blockers found during TASKS/ production

**Status: STOP.** Gate closed by human decision; no v1.5 produced. These are the specific
contradictions that make 16 task files unwritable without invention, per constraint 11.

Every item below was read from `docs/BLUEPRINT.v1.4.draft.md` on disk [VERIFIED]. None of
them is an architectural objection; each is a name, a number or a scope that the document
does not settle.

---

## BL-1 — Tool names disagree between §4.5 and §4.3 (blocks task 005)

§4.5 is described as "the **complete, authoritative** list of `tool_name` values", and it
lists the internal tools as:

```
echo.say   voice.transcribe   voice.speak   llm.summarize
```

§4.3, as amended by decision D3, grants permits to four actions with **different names**:

```
internal.echo   internal.transcribe   internal.speak   internal.summarize
```

Measured: 11 distinct `Ultron::Action::"..."` strings appear in §4.3, and 15 distinct
backticked tool names appear in the §4.5 table. The intersection is only the seven
GUI/file/exec tools. **None of the four internal names matches.** No sentence in v1.4 maps
one vocabulary to the other, and `CapabilityProof.policy_hash` is computed from the policy
bundle, so a mismatch is not cosmetic: Cedar evaluates `action` by exact entity name.

Consequences for `005_cedar_allow_deny.md`: it cannot say which string to use in its
"one allow / one deny" test, and its acceptance test (a permit fires for `echo.say` per §5.1
gate 1) has no policy entry to fire against.

**Three ways out, all one-line edits, and they are the human's call:**
(a) rename the four `internal.*` actions to the §4.5 names (`echo.say`, …) — least churn,
but then the "internal" namespace exists nowhere;
(b) rename the §4.5 tool strings to `internal.*` — touches §4.5, §5.1 gate 1, §5.2 and the
task list;
(c) add an explicit mapping table in §4.5 ("`tool_name` → Cedar action") — smallest edit,
keeps both, but means policy_hash depends on a table that must be kept in sync by hand.

## BL-2 — §2.6.3 assigns a "Phase 1 gate 15" that does not exist (blocks task 004)

The C6 fix (key acquisition before the write queue) ends with:

> Phase 1 gate 15 asserts exactly that.

Measured: §5.1's Phase 1 gate list runs **1 … 14**, with no 15. The list also now begins with
a gate numbered `0` (the F1 preflight), so gate *numbers* no longer match gate *order* either.

Consequence for `004_sqlite_migration.md`: its Acceptance section must cite a gate. The only
gate that covers this is a non-existent 15, so the file would either cite a wrong gate (a
fabrication) or ship with a dangling reference.

**Fix:** either add gate 15 to §5.1 ("with libsecret unavailable, startup exits once with
`E_KEYRING_UNAVAILABLE`, no restart loop"), or renumber and update the §2.6.3 reference.
Also worth fixing in the same edit: gate `0` should become `0` + explicit "preflight" label,
or the list should be relabelled `P1, 1..14` — right now "gate 0, gate 1, …, gate 14" reads
as 15 gates of which one is numbered zero.

## BL-3 — `006b` ordering conflicts with the file list (blocks task 006b's placement only)

The human's Task 3 list orders the files for tasks 001–015 with `006b` **after** `006`. §5.7's
spine block — as amended by the P10 fix — places `006b` **after 003 and before 004**:

```
001  002  003  006b  004  005  006  007 … 016 (vacant)
```

`TASKS/` directory listing order has no execution semantics in this protocol anyway: §0 says
"you only ever see one task from `TASKS/`", and every task file names its own prerequisites.
So this is a *documentation* inconsistency, not a scheduling one. I did **not** renumber the
files, because the 16 filenames were specified exactly and renumbering would be an unrequested
change to a human decision.

**Fix (one line):** state in §5.7 that the numeric prefix is a label, not a sequence, and that
`006b` runs before `004`. Or drop the `006b` label and call it `003b`.

## BL-4 — `010_landlock_sandbox.md` cannot have a runnable acceptance on any CI host (blocks task 010)

Task 010 is specified to carry gates **8, 11, 12, 13** plus spike **S0**. Measured facts:

* Gate 12 (`connect(1.1.1.1:11434) → EACCES`) requires a seccomp listener filter. On this
  host `seccomp(SET_MODE_FILTER, FLAG_NEW_LISTENER)` returns **`EACCES`** [VERIFIED — see
  `docs/spikes/S0.md`].
* S0 is a spike with its own criterion (§5.6), executed once, on a capable host — not a unit
  test that can be re-run as part of a task's acceptance.
* F1 now says such gates must **FAIL with `E_PREREQ_MISSING`** rather than skip. On a
  container host, task 010 therefore *cannot pass and cannot be skipped*: it is a permanently
  red task.

Consequence: a single task file that bundles four gates, one of which is a spike and three of
which need privileges the reference CI may not have, is unusable as written.

**Fix (proposed):** split into `010_landlock_sandbox.md` (gate 8 + ABI probe gate 11, both
runnable in a container) and `010b_seccomp_connect_supervisor.md` (gates 12–13, marked
"requires a host satisfying PREREQUISITES.md; red elsewhere by design"). S0 stays in
`docs/spikes/`, not in a task's Acceptance.

---

## What is *not* a blocker (checked, then dismissed)

* **`016` left vacant.** §5.7 says "(vacant — parity moved to 006b)". The human's list stops
  at 015. Consistent; no action.
* **§4.5 lists 15 tools but the table header said "16" in an earlier round.** Recount from
  the rendered table: 15 rows. The "16" was an arithmetic slip in my earlier audit prose, not
  in the blueprint. Corrected here so it is not repeated.
* **`TASKS/` has no `000`.** §5.7's spine starts at 001; the "gate 0" preflight (F1) is not a
  task. Defensible as-is; noted only because BL-2 mentions the gate-0 numbering.

## Why this stops instead of proceeding

Constraint 11 exists for exactly this shape of problem: four of sixteen files would have to
cite a name, a gate number, an order or an acceptance command that the blueprint does not
support. Writing them with plausible-looking references would produce a `TASKS/` tree that
*looks* authoritative and silently disagrees with the contract — the failure mode this whole
audit chain was built to prevent. Nothing here is architectural; all four are one-line
decisions, which is why they are cheap for a human to settle and expensive for an agent to
guess.

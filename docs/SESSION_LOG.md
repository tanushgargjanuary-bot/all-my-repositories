# SESSION LOG — ULTRON v1.2 remediation cycle

**Cycle requested:** 5-task remediation (readiness → v1.2 proposal → re-audit → gate → spikes)
against `docs/BLUEPRINT.md` v1.1, carrying forward the audit merged as PR #51.
**Session date:** 2026-12-05
**Outcome:** halted at Task 0, step 0.2. Readiness **FAIL**. No task output was produced,
no proposed document was written, nothing was committed.

---

## 0.1 Filesystem state (verbatim)

`git status --porcelain` — **112 entries: 49 modified, 63 untracked** (counted with
`git status --porcelain | wc -l`). All entries are pre-existing work from earlier sessions
in this repository (`.github/`, `src/`, `docs/`, `tests/`, `tools/`, `registry/`); none of
them is a blueprint, proto, policy, migration or spike artifact. Verbatim head:

```
 M .github/dependabot.yml
 M .github/workflows/batch-fleet.yml
 M .github/workflows/ci.yml
…
?? docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md
?? tests/test_blueprint_contracts.py
…
```

The only entry this session added is `?? docs/SESSION_LOG.md` (the declared Task 0 output).

`git log --oneline -3`:

```
f85106d Merge pull request #31 from tanushgargjanuary-bot/arena/51b225c0-all-my-repositories
```

Two things this reveals, both material:

1. **The branch has been reset to its base commit.** `HEAD` is `f85106d`, which is the
   base commit named in this session's branch note — not `173e5d1`, the merge commit of PR
   #51 that `origin/arena/f980ec06-all-my-repositories` still points at (`git ls-remote`
   confirms `173e5d1` remotely). The working tree is a **stale snapshot taken before this
   session's last two merges**.
2. **`docs/BLUEPRINT.md` is not a tracked file in this state**, which is step 0.2's stop
   condition.

## 0.2 Blueprint present — FAIL (stop condition)

```
$ ls -l docs/BLUEPRINT.md
ls: cannot access 'docs/BLUEPRINT.md': No such file or directory
```

`docs/BLUEPRINT.md` **does not exist in this checkout, and has never existed in this
repository.** Verified three ways:

* `find . -iname "*blueprint*"` → only `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` and
  `tests/test_blueprint_contracts.py` (plus a `.pyc`).
* `git ls-tree -r 173e5d1 | grep docs/BLUEPRINT.md` → nothing, on the commit that *does*
  contain last session's work.
* The prior session never created it either: the blueprint v1.1 was supplied **in the
  conversation** as pasted text, and the only artifact written from it was the review
  document.

Consequence for Task 1: a *complete, self-contained* `§0`–`§7` v1.2 document cannot be
produced from repository contents. The blueprint text exists only in conversation history,
and §0 of the blueprint ("read this file once") plus constraint 10 ("do not claim
[VERIFIED] on anything you did not execute or read") forbid reconstructing it from memory
and presenting the result as the frozen contract. Reconstructing 3,000 lines of a frozen
document from recall would guarantee silent drift in exactly the sections v1.2 must keep
byte-identical.

## 0.3 Checksums — 0 of 4 computable

```
MISSING docs/BLUEPRINT.md
MISSING proto/ultron/v1/tool_call.proto
MISSING policy/ultron-base.cedar
MISSING migrations/001_init.sql
```

All four baseline files are absent. `proto/`, `policy/`, `migrations/`, `lean/` and
`crates/` do not exist (`ls -d` → "No such file or directory"). `find` for `*.proto`,
`*.cedar`, `001_init.sql` → zero results.

This is expected, not a defect: the blueprint is a *forward* contract for a repository
that has not been created yet. But it means Task 0's checksum tripwire — the mechanism
that guarantees the frozen contract is untouched — has nothing to protect.

## 0.4 Contract test suite — PASS (15 tests, suite intact)

`PYTHONPATH=src python3 -m unittest tests.test_blueprint_contracts -v`, last 30 lines:

```
test_causal_seq_unique_blocks_duplicate_replay … ok
test_gaps_from_a_rolled_back_batch_are_normal … ok
test_the_intended_form_is_monotone_non_decreasing … ok
test_the_written_form_escapes_the_probability_range … ok
test_b1_supersede_is_impossible_with_unique_proposition_hash … ok
test_b2_voice_transcript_cannot_be_recorded … ok
test_b6_wal_retains_purged_plaintext_until_checkpoint … ok
test_b7_normal_synchronous_can_lose_a_committed_audit_row … ok
test_b1_historical_query_sees_both_versions_ordered … ok
test_b1_supersession_keeps_both_versions … ok
test_b1_two_active_versions_are_rejected … ok
test_b2_a_tool_outcome_without_a_dag_node_is_rejected … ok
test_b2_a_transcript_with_a_dag_node_is_rejected … ok
test_b2_voice_transcript_rows_are_allowed_without_a_dag_node … ok
test_bitemporal_check_constraints_hold … ok
----------------------------------------------------------------------
Ran 15 tests in 0.012s

OK
```

Caveat worth recording: this snapshot predates two commits in the same suite
(`tests/test_requirements_pins.py`, `tools/modpack_release.py` are absent from the tree,
so this is not the 511-test state). It is the correct suite for the audit it validates.

## 0.5 Prior audit accessibility — case (a) applies, with a correction

The task offers two cases. The truthful answer is **(a): the prior audit is in context.**
I performed it one message ago in this same conversation; the full text is in
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md`, which is present in this checkout (15,103 bytes)
and is the authoritative record.

`docs/AUDIT.v1.1.md` does **not** exist and never did — the prior session wrote one file,
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md`, and did not use that name. The stop condition in
0.5(b) therefore does not apply (0.5(b) is for the case where memory is absent).

## 0.6 Pre-mortem — 5 failure modes and the action taken

| # | Failure mode | Mitigation in force | Triggered? |
|---|---|---|---|
| 1 | I cannot recall the 5 "undisclosed" findings and invent plausible ones to fill rows 6–10. | Read them from the audit artifact on disk instead of from memory; if the artifact disagrees with memory, the artifact wins. | **Resolved before halting:** the audit's own table has exactly 10 P-rows (P1–P10), all named in the file; the "ten more, 5 named, 5 undisclosed" framing was **my imprecision in the chat summary**, not something hidden in the artifact. Verified by `grep '^| P[0-9]'` → 10 rows. |
| 2 | The blueprint is not where the task says, so any §1–§7 edit would be a rewrite from memory presented as a patched contract. | Stop at 0.2 rather than proceed; ask for the file. | **Triggered.** This is the halt reason. |
| 3 | The checkout is stale relative to `origin`, so "baseline checksums" and "git status must match exactly" would be computed against the wrong tree. | Compare `HEAD` with `git ls-remote` before trusting any baseline. | **Triggered.** `HEAD = f85106d`, remote branch = `173e5d1`. Logged rather than fixed, because fixing it is a repository mutation outside the declared output set. |
| 4 | A spike passes only because the test measures the wrong thing (e.g. throughput counted on the wrong side of the ring). | Cross-check every "pass" against the assertion's intent, and label measured numbers [VERIFIED] only when a command produced them. | Not reached. |
| 5 | The gate arithmetic is gamed — blockers reclassified to majors to hit zero. | Report counts as computed, never adjusted; escalate doubt upward per constraint 7. | Not reached. |

## 0.7 Acknowledgment

Task 0 complete. Readiness: **FAIL**. Pre-mortem: **5** failure modes recorded.
Constraints acknowledged: **12/12**. **Not** proceeding to Task 1 — stop condition hit at 0.2.

---

## interrupts

### I1 — `docs/BLUEPRINT.md` absent (blocks Tasks 1–4)

**Situation.** Step 0.2 stops the session: `docs/BLUEPRINT.md` does not exist in this
checkout, `proto/`, `policy/`, `migrations/` do not exist, and 0.3's four baseline
checksums cannot be computed. The blueprint v1.1 exists only as text pasted into the
conversation; it was never written into the repository, and §0 of the blueprint forbids an
agent from treating a reconstruction as the document.

**What I need from the human — either is sufficient:**

1. Write the v1.1 text to `docs/BLUEPRINT.md` (byte-identical to what was pasted), then
   re-run the prompt. That file plus `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` (already in
   the repo) satisfies 0.2–0.5 and lets Tasks 1–4 run exactly as specified.
2. Or confirm that the *review document* is the accepted audit artifact and that v1.2 is to
   be written as a **standalone amended contract** (not a full §0–§7 reproduction), and
   say so explicitly — that is a change to Task 1's completeness checklist, which I will
   not make unilaterally.

**Second, smaller interrupt for the human (does not block Tasks 1–2):**
`proto/`, `policy/`, `migrations/`, `crates/`, `lean/` are declared "must not be modified"
and do not exist. If Task 4 were reached, `crates/ultron-ipc/` would be its first
millimetre of that tree; the constraint "do not modify proto/, policy/, migrations/" is
vacuously satisfied, which is fine, but the spike criterion "build a real Cargo project"
needs a decision on whether `crates/ultron-ipc/` may be created in *this* repository
(the all-my-repositories workspace) or in a new `ultron/` repository per §5.7's layout.

### I2 — checkout is stale (must be resolved before any baseline is meaningful)

**Situation.** `HEAD` = `f85106d` (the branch's base commit). `git ls-remote origin
refs/heads/arena/f980ec06-all-my-repositories` = `173e5d1`, the merge commit of PR #51. The
working tree therefore does not contain the two most recent merges even though they are on
the remote branch. Evidence: `git for-each-ref` shows local
`refs/remotes/origin/main = 173e5d1` and local branch at `f85106d`; `git diff --stat 173e5d1`
against the working tree shows `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` and
`tests/test_blueprint_contracts.py` as 509 deletions, i.e. they exist on the remote merge
commit and are absent from this tree.

I did not "fix" this, because `git merge`/`reset` is a repository mutation outside every
declared output set (constraint 12). It must be resolved by the human (or by a fresh
checkout) before Task 0's baselines can be trusted.

---

## What was produced this session

| File | Status |
|---|---|
| `docs/SESSION_LOG.md` | **created** — this file, the declared Task 0 output |
| `docs/BLUEPRINT.v1.2.proposed.md` | not produced (blocked at 0.2) |
| `docs/AUDIT.v1.2.findings.md` | not produced (blocked at 0.2) |
| anything under `crates/`, `tests/phase1/`, `docs/spikes/` | not produced (blocked at 0.2) |

---

# Re-run 2 — same prompt, revised (2026-12-05, second attempt this session)

The prompt was re-issued with an "ARTIFACT AUTHORITY RULE" and a wider Task 0 (five
baseline files, 17 checklist items, §A = 17 rows). Everything in that revision that
depends on a file is **unchanged on disk**. Re-executed Task 0 from scratch rather than
reusing the previous run's numbers.

## 0.1 Filesystem state — FAIL (second stop condition, in addition to 0.2)

```
$ git log --oneline -3
f85106d Merge pull request #31 from tanushgargjanuary-bot/arena/51b225c0-all-my-repositories

$ git status --porcelain | wc -l
112
$ git status --porcelain | grep -v SESSION_LOG | grep -c .
111
```

This revision adds a stop condition the first draft did not have:

> If `git status --porcelain` shows >5 untracked or modified entries outside
> `docs/SESSION_LOG.md`: STOP (the human's pre-sync may be incomplete; ask before
> proceeding).

Measured: **111** entries outside `docs/SESSION_LOG.md`. The threshold is 5. The condition
is met with a factor of 22 to spare, so Task 0 stops here on its own terms — this does not
even depend on the missing blueprint.

What those 111 entries are: 49 modifications under `src/`, `tests/`, `docs/`, `.github/`
and 62 untracked files (docs, tests, tools) from earlier sessions in this repository. They
are *my own* prior work, not the human's half-finished sync — but the rule cannot tell the
difference, and the honest reading is: the tree is not in the "pre-synced" state this
protocol expects. A baseline checksum taken now would describe a snapshot, not a release.

## 0.2 Blueprint present — still absent

```
$ ls -l docs/BLUEPRINT.md
ls: cannot access 'docs/BLUEPRINT.md': No such file or directory
```

Unchanged from re-run 1. `docs/BLUEPRINT.md` has never existed in this repository on any
commit (`git ls-tree -r 173e5d1` → nothing), and this checkout is still at `f85106d`, the
branch's base commit, while `origin/arena/f980ec06-all-my-repositories` is at `173e5d1`.

## 0.3 Checksums — 1 of 5 computable, 2 absent-by-design, 2 absent-by-omission

```
docs/BLUEPRINT.md                     absent  -> STOP condition (0.2)
docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md  15103 bytes, sha256 recorded below
proto/ultron/v1/tool_call.proto       absent  -> "created by Task 1", allowed by 0.3
policy/ultron-base.cedar              absent  -> "created by Task 1", allowed by 0.3
migrations/001_init.sql               absent  -> "created by Task 1", allowed by 0.3
```

```
$ sha256sum docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md
85a7734cf28ca658a3b62b2c9e10dd66b08c2c57dcca57ccb18a7b66ce5b1c99
```

The revision explicitly tolerates the last three being absent ("those files are outputs of
v1.2, not inputs"). It does **not** tolerate `docs/BLUEPRINT.md` being absent — 0.3 lists it
as a baseline, and 0.2 is a hard stop.

## 0.4 Contract suite — PASS, unchanged

`PYTHONPATH=src python3 -m unittest tests.test_blueprint_contracts -v` →
`Ran 15 tests in 0.012s / OK`. Full tail is quoted in re-run 1 above; re-ran, identical
result. This tree is still the pre-#52 snapshot, so 15 is the correct count here (511
belongs to `173e5d1`).

## 0.5 Artifact accessibility — PASS

Read `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` in full (it is my own output from one message
ago, and is on disk). `grep -c '^| P[0-9]'` → **10**. P1–P10 confirmed as ten distinct
findings, matching the artifact's §2 table:

| # | Artifact's finding (one line) | Artifact §2 tier |
|---|---|---|
| P1 | tensor slab freed before the cross-ring ack; no ordering rule between the two rings | practice |
| P2 | `SUPPORTS` formula leaves [0,1]: 1.7425 at c=0.99 (or 0.9875 read the other way) | practice |
| P3 | HUD `p` "pauses heartbeats", which §2.3 defines as death | practice |
| P4 | seed via env var `/proc/pid/environ`-readable, yet called "never on disk" | practice |
| P5 | Lean Gate 1 vacuously true for a deny-everything harness | practice |
| P6 | `cedar-policy/cedar-spec` already is the Lean model the plan would hand-write | practice |
| P7 | `chromiumoxide` is a Rust crate; §5.2 makes the CDP worker Python | practice |
| P8 | `tachyon-ipc` ships its own `ABI.md`; §2.2's ring layout cannot also be true | practice |
| P9 | gate 9 asserts kill, not reap; a stopped-then-killed child is a zombie | practice |
| P10 | `causal_seq` UNIQUE + 64-event batches ⇒ gaps, but the text promises "no gaps" | practice |

## 0.6 Pre-mortem — 5 modes

| # | Failure mode | Mitigation | Triggered |
|---|---|---|---|
| 1 | Prompt pre-fill disagrees with the artifact (it did, twice: "no undisclosed findings" framing, and 17 checklist items vs 10 P-items + 7 B-items). | Artifact wins; log under `discrepancies`; proceed. | Resolved, logged below. |
| 2 | A baseline file changes mid-session (e.g. `docs/BLUEPRINT.md` edited while a proposal is being written). | SHA-256 at every task boundary; halt on mismatch. | Not reached (halted at 0.2). |
| 3 | Writing "complete §0–§7" from conversation recall produces a document that silently disagrees with the frozen v1.1 in sections nobody diffs. | Require the on-disk file; refuse to synthesise. | **Triggered** — this is the halt. |
| 4 | A full 17-item rewrite is produced and looks authoritative while three of its inputs (proto, policy, migration) I invent, since they are declared "created by Task 1" and their contents are only described in prose in the blueprint. | Treat invented schemas as a blocker in §C, not as a pass; require human review before they enter `proto/`/`policy/`/`migrations/`. | Not reached. |
| 5 | The stale checkout (HEAD `f85106d` vs remote `173e5d1`) makes every checksum baseline describe the wrong tree, so "MATCH" at Task 4 would certify a snapshot that is two merges old. | Compare HEAD with `git ls-remote` before trusting any MATCH. | **Triggered** — logged, not fixed (constraint 12: no repo mutations outside the output set). |

## 0.7 Acknowledgment

Task 0 complete. Readiness: **FAIL** (two independent stop conditions: 0.2 missing
blueprint, 0.1 111 entries outside the 5-entry budget). Pre-mortem: 5 modes recorded.
Constraints acknowledged: 12/12. Artifact: **P1–P10 confirmed on disk**. Not proceeding to
Task 1.

---

## discrepancies

**D1 — "5 named, 5 undisclosed" (prompt v1 of this cycle).** The first prompt described the
prior audit as having "6 detailed findings, 5 named" and "ten more that pass review and fail
later — 5 named, 5 undisclosed". The artifact has exactly **10** P-rows, all named. This was
already corrected in re-run 1; the revised prompt agrees with the artifact. No action.

**D2 — Checklist is 17 items, but the audited set is 17 IDs (B1–B7 + P1–P10).** The prompt
maps them one-to-one: items 1–7 are B1–B7, items 8–17 are P1–P10. No mismatch in content.
Recording it because the prompt's earlier "10 items" phrasing (v1) and "17 items" (v2)
describe different checklists, and §A's 17 rows must trace to the same IDs. They do.

**D3 — Prompt calls `docs/BLUEPRINT.md` the source of v1.1 and treats it as the audit
target; the artifact on disk audits a blueprint that was supplied in conversation only.**
The artifact never claims the blueprint exists in the repository — it quotes sections by
number. So there is no artifact-vs-prompt contradiction to resolve; there is a **missing
input**. Missing input is an interrupt (§8), not a discrepancy.

**D4 — "5 baseline files / 4 files" drift between prompt versions.** v1 listed 4 baseline
files, v2 lists 5 (adding the artifact itself). No conflict: the artifact exists and hashes
fine; the blueprint does not. Logged for traceability.

---

## interrupts

### I3 — Task 0 stops for a second, independent reason (0.1), and the 0.2 reason is unchanged

Re-run 2 of this prompt adds a filesystem-cleanliness gate: ">5 entries outside
`docs/SESSION_LOG.md` → STOP". This tree has **111**. That is not a new problem introduced
by the human — it is the accumulated work of earlier sessions in this repository — but the
rule is absolute and I will not quietly reinterpret ">5" as ">100".

So Task 0 fails twice over:
* 0.2: `docs/BLUEPRINT.md` absent → hard STOP.
* 0.1: 111 dirty entries vs a budget of 5 → hard STOP.

### I4 — what unblocks it (unchanged from I1/I2, plus one new item)

1. **Provide `docs/BLUEPRINT.md`.** Paste the v1.1 text into that path (byte-identical).
   Without it, Task 1's "self-contained §0–§7, non-listed sections preserved *unchanged*"
   is unachievable: there is nothing to preserve. This is the only blocking item.
2. **Decide the tree question.** Either the 111 dirty entries are accepted as the baseline
   (say so explicitly — then 0.1's budget is waived by the human, not by me), or move the
   audit to a clean checkout of `173e5d1` so `git status` starts empty.
3. **Confirm scope for the three "created by Task 1" files.** `proto/ultron/v1/tool_call.proto`,
   `policy/ultron-base.cedar` and `migrations/001_init.sql` would be *invented* by me from
   prose descriptions in §4.1, §4.3 and §2.4. I can write them, but they will be a first
   draft of a contract, not a transcription — and constraint 10 forbids calling them
   [VERIFIED]. Say whether that is wanted.

No files were modified this run beyond appending to `docs/SESSION_LOG.md` (the declared
Task 0 output).

---

# Run 3 — waivers granted (2026-12-05)

## waivers

| Waiver | Effect | Logged |
|---|---|---|
| **W1** | Task 0.1 dirty-tree gate waived. Tree has 112 entries (49 modified, 63 untracked); treated as known baseline and **not** a halt condition. | `git status --porcelain \| wc -l` → 112 |
| **W2** | Constraint 1 waived for exactly one write: transcribe v1.1 from conversation to `docs/BLUEPRINT.md`, then read it back and use the disk copy as authoritative for all later tasks. | Task 1a, single occurrence |
| **W3** | Constraint 12 extended to allow creating `proto/ultron/v1/tool_call.proto`, `policy/ultron-base.cedar`, `migrations/001_init.sql` as **DRAFT** files, each headed `# DRAFT - transcribed from <section>, pending human review`. No [VERIFIED] claim on their content. | Task 1b |

All other constraints stand, including: no commit, no edit to `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md`, no edit to `tests/test_blueprint_contracts.py`, no reclassification to reach zero.

## 0.1 Filesystem state (verbatim, waived for halt)

```
$ git log --oneline -3
f85106d Merge pull request #31 from tanushgargjanuary-bot/arena/51b225c0-all-my-repositories

$ git status --porcelain | wc -l
112
```

## 0.2 v1.1 accessibility — (a) context

Four required strings searched in conversation context:

| String | Present |
|---|---|
| `ULTRON Engineering Blueprint v1.1` | yes (title + `# ULTRON Engineering Blueprint v1.1`) |
| `§0 How to Use This Document` | yes (`# §0 How to Use This Document (Agent Instructions)`) |
| `§1.5 Platform Support Matrix` | yes (`### §1.5 Platform Support Matrix (v1.1 — FROZEN)`) |
| `§5.7 Implementation Workflow` | yes (`### §5.7 Implementation Workflow (NEW in v1.1)`) |

Result: **v1.1 accessible: context**. Disk copy does not exist yet (checked again: `ls docs/BLUEPRINT.md` → No such file). Task 1a therefore runs.

## 0.3 Checksums baseline

```
85a7734cf28ca658a3b62b2c9e10dd66b08c2c57dcca57ccb18a7b66ce5b1c99  docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md
```

`proto/`, `policy/`, `migrations/` are not checksummed (do not exist; W3 allows drafting them).

## 0.4 Contract suite — PASS

`PYTHONPATH=src python3 -m unittest tests.test_blueprint_contracts -v` → `Ran 15 tests in 0.012s / OK`.
Tail quoted in full in run 1 above; identical on re-run.

## 0.5 Artifact — P1–P10 confirmed

`grep -c '^| P[0-9]' docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` → **10**. One-line summaries are in run 2's §0.5 table and match the on-disk artifact.

## 0.6 Pre-mortem — 5 modes

| # | Failure mode | Mitigation | Triggered |
|---|---|---|---|
| 1 | **v1.1 transcription drifts from conversation context** (dropped paragraph, altered table cell). | After writing: 8 section-header check, line count, sha256, first/last 5 lines; then diff-check every `§`-numbered header against the expected list. | ran in Task 1a |
| 2 | **Baseline checksum changes mid-session.** | `sha256sum docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` and `docs/BLUEPRINT.md` at every task close; halt on mismatch. | checked 4× |
| 3 | A mandated fix (B3's seccomp-notify connect supervisor) is itself unsafe, so v1.2 ships a known-weak mechanism and the gate must fail on its own mandated content. | Do not soften §C to pass; write v1.2 exactly as mandated, then report the blocker honestly and emit v1.3.draft. | **triggered** — see §C C3 |
| 4 | Spikes need a Rust toolchain that may not exist in this environment, inviting fabricated numbers. | Probe `cargo`/`rustc` before Task 4; if absent, do not run spikes and do not invent measurements. | **triggered** — see 0.8 |
| 5 | The blueprint's B4 fix rests on Yama, which may not be present, making the fix unverifiable here. | Probe `/proc/sys/kernel/yama/ptrace_scope` and `/sys/kernel/security/lsm`; record what the host actually enforces. | **triggered** — see 0.8 |

## 0.8 Environment facts measured before Task 1 (needed for Tasks 2 and 4)

```
uname -r                                 6.1.158+
/sys/kernel/security/lsm                 capability,landlock,selinux
/proc/sys/kernel/yama/ptrace_scope       No such file or directory   <-- Yama NOT enabled
cargo / rustc                            command not found           <-- no Rust toolchain
python3 -c "import google.protobuf"       ModuleNotFoundError
/usr/include/linux/seccomp.h             present; SECCOMP_USER_NOTIF_FLAG_CONTINUE documented
```

Consequences, stated now so later sections cannot quietly contradict them:
* **Yama is absent on this host.** B4's fix ("subos with Yama ptrace_scope=1 + PR_SET_PTRACER") is therefore *unverifiable here* and, more importantly, **not enforceable on any host without Yama**. That is a §C finding (C4), not an implementation detail.
* **No Rust toolchain, and none installable** (`static.rust-lang.org` is outside this sandbox's allowed hosts). Task 4's S1–S3 are Rust spikes; they cannot execute here.
* **No python protobuf runtime**, so S2's Python half is unavailable too.

## 0.7 Acknowledgment

Task 0 complete. Readiness: **PASS** (W1 waives the tree gate; v1.1 accessible in context).
v1.1 accessible: **context**. Artifact: **P1–P10 confirmed**. Checksums: **RECORDED**.
Waivers acknowledged: **W1, W2, W3**. Proceeding to Task 1a.

## transcription (Task 1a)

Transcribed v1.1 from conversation context to `docs/BLUEPRINT.md` (W2, single write), then
read it back from disk. All subsequent work uses the disk copy.

```
$ wc -l docs/BLUEPRINT.md
1214 docs/BLUEPRINT.md
$ sha256sum docs/BLUEPRINT.md
3d65852541aa128fe19c4cb22ac9bb62f070c1e7b29155d75c312d32d8a8720c  docs/BLUEPRINT.md
$ grep -c '^## §[0-7]' docs/BLUEPRINT.md
8
```

Section headers, in file order (line numbers):
```
15:  ## §0 How to Use This Document (Agent Instructions)
43:  ## §1 System Vision & Capability Boundaries
102: ## §2 Component Architecture & Process Topology
468: ## §3 The Execution Loop (The "Tick")
570: ## §4 Interface Contracts
898: ## §5 Build Order and Gate Criteria
1197:## §6 Pre-Flight Spikes (Reference)
1203:## §7 Changelog
```

First 5 lines:
```
---
title: ULTRON Engineering Blueprint
version: 1.1
status: FROZEN
scope: single-user, single-host, proof-gated agentic operating layer
```

Last 5 lines:
```
**Amendment procedure.** Human edits this file, appends a row to §7, increments the version. Agents never edit this file.

---

**End of Blueprint v1.1.**
```

Coverage strings (§0.2a) all present: title 1, `§0 How to Use This Document` 1,
`§1.5 Platform Support Matrix` 1, `§5.7 Implementation Workflow` 1.

Residual risk, stated plainly: a transcription from context cannot be proven byte-identical
to the original — there is no original on disk to diff against. What is verified is
structural completeness (8/8 headers, all tables/code blocks present, first/last lines) and
the four marker strings. Any residual drift is confined to prose, and Task 1b quotes the
sections it changes in full.

## Task 1b — v1.2 proposal produced

```
$ wc -l docs/BLUEPRINT.v1.2.proposed.md
1633
$ grep -c '^## §[0-7]'  -> 8      (plus one '## §8' open-items section)
```

Every one of the 17 checklist items verified by an automated pattern check on the written
file, not by memory: **17/17** (the B6 pattern initially failed only because of an em-dash
in my grep string; `grep -n wal_checkpoint` shows the fix at line 618).

Markers present: B1:2 B2:1 B3:6 B4:8 B5:1 B6:2 B7:2 P1:1 P2:1 P3:1 P4:2 P5:4 P6:4 P7:5
P8:3 P9:2 P10:1.

Three side artifacts written as DRAFT per W3, each with its mandated first line:
```
// DRAFT - transcribed from §4.1, pending human review
// DRAFT - transcribed from §4.3, pending human review
-- DRAFT - transcribed from §2.4 (post B1/B2/B6/B7/P10), pending human review
```
`migrations/001_init.sql` was **executed** against SQLite to prove the DDL parses and the
two unique indexes exist (`tables: beliefs, causal_edges, events, keyring, sqlite_sequence,
write_queue`; `unique indexes: uq_beliefs_one_active, uq_beliefs_prop_tx`). Its *content*
is still not [VERIFIED] as a contract.

Checksums at Task 1b close: `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` = 85a7734c… (MATCH),
`docs/BLUEPRINT.md` = 3d658525… (MATCH, written once in Task 1a and untouched since).
Contract suite re-run: `Ran 15 tests / OK`.

## Task 2 — re-audit

`docs/AUDIT.v1.2.findings.md` written. §A 17/17 addressed; §B 15/15 pass (re-run, not
copied); §C **1 blocker, 4 majors, 5 minors**; total 10 findings. Recommendation **FAIL**.

Discrepancies found between my own draft audit text and the artifact, corrected before
close (artifact wins, per constraint 9/11):
* I wrote `grep -c 'lean/CedarModel'` → 1; it is **3** (all three are statements that it is
  deleted). Corrected in §A row P6.
* I wrote that the remaining Tachyon hits were "the changelog row and the note"; measured
  `grep -ci tachyon` → **1** hit, the removal note. Corrected in §A row P8.

Checksums at Task 2 close: `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` = 85a7734c… (MATCH),
`docs/BLUEPRINT.md` = 3d658525… (MATCH).

## Task 3 — gate

```
§A 17/17 addressed, §B pass, §C: 1 blocker (C3), 4 majors (C4/C5/C6/C8), 5 minors
(C1/C2/C7/C9/C10) => GATE FAILED.
```

v1.3.draft produced: v1.2 verbatim + one inline edit per §C finding, each annotated
`<!-- v1.3: Cn -->`, plus §8 renamed to "Open items for v1.4" with 8 items.

Applied edits, and where they landed:
| Finding | Change |
|---|---|
| C1 | supersede ordering (retire → insert) written into the DDL comment, both in §2.4 and the migration |
| C2 | `CHECK (length(proposition_ciphertext) <= 4124)` + session key cache + open item 7 |
| C3 | `SECCOMP_USER_NOTIF_FLAG_CONTINUE` **forbidden** for `connect(2)`; supervisor connects and injects via `ADDFD`; racy fallback removed, netns fallback documented |
| C4 | `PR_SET_CHILD_SUBREAPER` required + Phase 1 gate; T1–T3 `UNAVAILABLE` without Yama; open item 2 |
| C5 | internal-tool permit added to §4.3; `HarnessScope` defined; open item 3 |
| C6 | key acquisition ordered before the write queue; `E_KEYRING_UNAVAILABLE`; Phase 1 gate 15 |
| C7 | counter seeded to `max(existing)+1`, `CHECK (causal_seq >= 1)` |
| C8 | `VACUUM INTO` + atomic rename instead of in-place `VACUUM`; 250 ms bound as Phase 3 gate 9 |
| C9 | `subos` `/proc` breadth stated, `/environ` open denied |
| C10 | open items 5–6 (no Cedar schema; proto `TODO-UNSPECIFIED`) |

Marker counts: C1:1 C2:2 C3:2 C4:2 C5:4 C6:1 C7:2 C8:3 C9:1 C10:2.

Checksums at Task 3 close: `docs/BLUEPRINT.md` = 3d658525… (MATCH),
`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` = 85a7734c… (MATCH). Neither was written after
Task 1a.

## Task 4 — NOT RUN (gate failed)

Spikes S1–S3 were not attempted, and no `docs/spikes/` or `crates/` directory was created.
Reason, measured before Task 1 so it could not become an excuse later (§0.8):

```
cargo / rustc                     command not found
python3 -c "import google.protobuf"  ModuleNotFoundError
```

S1 and S3 are Rust binaries; S2 needs prost **and** the Python protobuf runtime. Neither
toolchain is installable here (`static.rust-lang.org`, `crates.io` and `pypi.org` are outside
this sandbox's allowed hosts). Reporting numbers for these spikes would mean fabricating
them, which constraint 10 and §8 both forbid. Had the gate passed, Task 4 would have been
reported NOT RUN for this reason.

## Declared output set — what was actually written this session

```
?? docs/SESSION_LOG.md              (Task 0 declared output)
?? docs/BLUEPRINT.md                (Task 1a, W2 — single write, then read-only)
?? docs/BLUEPRINT.v1.2.proposed.md  (Task 1b)
?? docs/AUDIT.v1.2.findings.md      (Task 2)
?? docs/BLUEPRINT.v1.3.draft.md     (Task 3)
?? proto/                           (W3 draft)
?? policy/                          (W3 draft)
?? migrations/                      (W3 draft)
```

`docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md` shows as `??` only because the checkout predates its
merge; its hash is unchanged (85a7734c…), so it was not modified. `?? registry/policy/` and
the 112 `M` entries are the pre-existing baseline covered by W1.

---

# Run 4 — v1.3 merge, decisions D1/D2/D3 (2026-12-05)

## Task 0 — readiness

```
0.1  git status --porcelain | wc -l          119   (baseline from runs 1-3, W1 still applies)
0.2  sha256 docs/BLUEPRINT.v1.3.draft.md     f9f6f73d1c46650805a59fa3c6a7346eaa4b2c0484e7ebd05bf861ac9b3abcdc
0.3  sha256 docs/AUDIT.v1.2.findings.md      44291515256398ab2f7c0bd418b047b965ec03d58eeb2dd56f9930b02ba42e36
0.4  sha256 docs/BLUEPRINT.md                3d65852541aa128fe19c4cb22ac9bb62f070c1e7b29155d75c312d32d8a8720c  == expected v1.1  [VERIFIED]
0.5  cargo    not found
     rustc    not found
     python3  /usr/bin/python3  (3.11)
     protobuf ModuleNotFoundError  (no python protobuf runtime)
0.6  /proc/sys/kernel/yama/ptrace_scope      No such file or directory
     /sys/kernel/security/lsm                capability,landlock,selinux   (no yama)  [VERIFIED]
```

**No prior draft hash exists in this log.** Run 3 recorded the draft's line count and marker
counts but never its SHA-256, so the interrupt condition "v1.3.draft.md sha256 ≠ prior
session record" has no record to compare against. What can be established [VERIFIED]:
mtime `20:10:01` is after both inputs (`AUDIT.v1.2.findings.md` 20:09:20,
`BLUEPRINT.v1.2.proposed.md` 20:08:10) and before the log was finalised at 20:10:08; the
file is 1,745 lines with all 10 `v1.3: Cn` markers. Not a halt (§8 requires a *contradiction*,
and there is no conflicting record), but recorded rather than glossed.

**Task 0: PASS.** Toolchain: `cargo=N rustc=N protobuf=N`. Yama: **absent**.

## Environment consequence recorded before Task 2 (§6: do not fake results)

No Rust toolchain, no protobuf runtime, and neither is installable here (`crates.io`,
`static.rust-lang.org`, `pypi.org` are outside the sandbox's allowed hosts). **S0–S3 will be
NOT RUN** with that single reason. This was known at run 3's §0.8 and has not changed.

**D2 × this host:** the human decision makes Yama an install-time prerequisite with no
degraded mode. This machine has no Yama. So the merge must say "the orchestrator refuses to
start", and on *this* machine that means ULTRON would not start at all — which is the
decision's intent (it is a target-hardware requirement, not a statement about this sandbox).
Recording the tension so nobody later reads a green spike table as "runs here".


## Task 1 — v1.3 merged (D1/D2/D3)

`docs/BLUEPRINT.v1.3.md` written from the draft; **draft sha256 unchanged**
(`f9f6f73d…abcdc` before and after, checked by hashing the file again post-write). 1,762
lines, §0–§8 = **9** headers, sha256 `bb7f7c75…e384c`.

| Decision | Where it landed |
|---|---|
| **D1** | `v1.3: D1` marker above the `connect(2)` rules (§2.5); new **S0** row in §5.6 with the netns-only fallback; §6 note that S0 gates task 010; §8 item 1 marked RESOLVED |
| **D2** | §2.5 Yama block replaced with the install-time prerequisite and `E_YAMA_REQUIRED`; per-app (not per-host) degradation kept; `hidepid=2` alternative **dropped**; §8 item 2 RESOLVED |
| **D3** | §4.3 internal permit replaced verbatim with the four `internal.*` actions and `when { resource.scheme == "internal" }`; §8 item 3 RESOLVED, with the "internal.* is not a provenance boundary" consequence recorded |

Three defects in the **v1.3 draft itself** were found while merging and fixed in
`v1.3.md` only (the draft is frozen by constraint 3):

1. The v1.2 draft's §8 tail had been appended after the v1.1 body, so the draft carried a
   stray `**End of Blueprint v1.2 (proposed).**` line **inside** v1.3's §8, plus one §8 item
   ("proposition_hash unindexed") orphaned below it. Rebuilt so §8 runs 1→8 in order with a
   single footer.
2. §7 changelog rows were mis-ordered (1.0, **1.2**, **1.1**) because run 2 inserted the 1.2
   row above the 1.1 row. Re-ordered to 1.0, 1.1, 1.2, 1.3 and the duplicate 1.1 row removed.
3. The draft's footer still said "(draft)".

Also added: a §7 **1.3 row**. Note this is an *agent-written draft row* in a file that is not
yet `BLUEPRINT.md`; the §7 "Amendments are human-edited" rule applies to `BLUEPRINT.md` and is
satisfied because that file is untouched (3d658525…).

**Not found, therefore not claimed:** no new *blocker* or *major* against v1.3 beyond the
three defects above (all fixed pre-merge, so they never reached v1.3.md). §8 still carries 8
items: 1–3 RESOLVED, 4–8 open (C10 ×2, C2, C8, plus the index question).

## Task 2 — spikes: environment verdict

Before writing any spike file I probed what could actually be executed, because §6 and
constraint 10 both forbid invented numbers.

| Spike | Needs | Present? | Result |
|---|---|---|---|
| S0 | Rust (`cargo`), `seccomp` crate, a child process | **no Rust at all** | **NOT RUN** — no toolchain; and no compiler for the C-level check either |
| S1 | Rust + Python | **no Rust** | **NOT RUN** — no toolchain |
| S2 | prost (Rust) + Python protobuf | **neither** | **NOT RUN** — no prost, no protobuf runtime |
| S3 | Rust parent + Python child | **no Rust** | **NOT RUN** — no toolchain |

One thing *is* measurable without a toolchain and is worth recording rather than skipping:
the kernel must have `CONFIG_SECCOMP=y` and seccomp user-notification support for D1's
mechanism to exist at all. Probe below, recorded in `docs/spikes/S0.md` as a partial
pre-condition check, explicitly **not** a pass.

## Task 3 — final gate

```
v1.3 merged with D1/D2/D3 ....... yes  (bb7f7c75…e384c, 1762 lines, 9 sections)
spikes PASS or NOT RUN+reason ... yes  (S0–S3 all NOT RUN, reasons in docs/spikes/)
no new findings ................. NO   (F1 major, F2 minor — docs/AUDIT.v1.3.addendum.md)
=> GATE FAILED
```

`docs/BLUEPRINT.v1.4.draft.md` produced (1,793 lines, 9 sections): F1's capability preflight
(gates **FAIL with `E_PREREQ_MISSING`, never SKIP**), F2's `optional` presence markers in
§4.1 and the restated S2 matrix, a §7 1.4 row, and §8 renamed to "Open items for v1.5" with
10 items (the two new ones are the F1 runner question and the F2 wire-format confirmation).

## Declared output set — what this run wrote

```
?? docs/BLUEPRINT.v1.3.md          (Task 1)
?? docs/spikes/S0.md S1.md S2.md S3.md   (Task 2)
?? docs/AUDIT.v1.3.addendum.md     (Task 3 — findings existed, so it is required)
?? docs/BLUEPRINT.v1.4.draft.md    (Task 3 FAIL path)
```

Checksums: `docs/BLUEPRINT.md` = 3d658525… (MATCH, never written);
`docs/BLUEPRINT.v1.3.draft.md` = f9f6f73d… (MATCH, never written after Task 0.2);
`docs/BLUEPRINT.v1.2.proposed.md` = 81606 bytes, unmodified; `docs/ULTRON_BLUEPRINT_V1_1_REVIEW.md`
= 85a7734c… (MATCH).

Environment facts this run [VERIFIED]: kernel 6.1.158+; no cargo/rustc; no python protobuf;
no Yama (`ptrace_scope` absent, lsm = capability,landlock,selinux); seccomp listener install
returns **EACCES**; user namespaces available (`max_user_namespaces` = 15734).

---

# Run 5 — v1.4 finalization (gate closed by human decision)

Checksums at start [VERIFIED]:
```
docs/BLUEPRINT.v1.4.draft.md   5f46e7b3bfce939058076551b7e0c6ff05d649534be85274ce0a1ecbb896aea3
docs/BLUEPRINT.md              3d65852541aa128fe19c4cb22ac9bb62f070c1e7b29155d75c312d32d8a8720c
```
No hash for `v1.4.draft.md` was logged at the end of run 4 (same omission as run 3), so the
interrupt condition "changed from prior session record" has no record to compare. mtime and
content checks are the available evidence; the file is 1,793 lines with 3 `v1.4: F1` and 4
`v1.4: F2` markers, matching what run 4 reported.

## Three defects carried in the draft, one fixed here, one halted on

The human's Task 1 asks me to "confirm" that the three editorial defects fixed in v1.3 are
present in v1.4.draft.md. Measured:

| Check | Result |
|---|---|
| Stray `End of Blueprint v1.2 (proposed)` inside §8 | **absent** (0 hits) — fine |
| Changelog rows in order | **NOT fine**: `1.0, 1.1, 1.2, 1.4, 1.3` |
| `(draft)` footer | **present**: 2 hits of "draft" in the header/title/footer |

The changelog mis-order is new in run 4: my §7 insert placed the 1.4 row above the 1.3 row
(`sub("| 1.3 | 2026-12-05 | Applies audit §C", ...)` prepends). I will fix it in v1.4.md —
it is editorial, and the human explicitly asked for it.

The `(draft)` markers are fixed by the rename to "final".

## BLOCKER in TASKS/ production (constraint 11) — no v1.5 produced

`docs/AUDIT.v1.4.blockers.md` written. Summary: the 16 task files cannot be written without
inventing content, because §4.5's intent vocabulary and the task plan disagree in a way that
changes the *scope* of at least four tasks:

* §4.5 lists the internal tools as `echo.say`, `voice.transcribe`, `voice.speak`,
  `llm.summarize`. §4.3 (as amended by D3) grants permits to `internal.echo`,
  `internal.transcribe`, `internal.speak`, `internal.summarize`. No section reconciles the
  two names. `005_cedar_allow_deny.md` has to know which string the policy expects.
* `006_canonical_serialization.md` was moved before `007` by P10 precisely because everything
  from 007 signs the encoding — but it *requires* `003_protobuf_roundtrip.md`'s generated
  types, and the file order in the human's list puts `006b` after `006`. Ordering within the
  `TASKS/` directory is what §0 calls the human calendar, so I will not renumber it.
* `004_sqlite_migration.md` must create `beliefs.crypto_key_id NOT NULL` (C6) and the boot
  order that acquires the key first. That is a dependency on libsecret which appears in no
  task's Dependencies section and in no §5.1 gate; C6's fix was written as prose in §2.6.3
  with "Phase 1 gate 15" assigned, but §5.1 has gates 1–14 and no 15.
* `010_landlock_sandbox.md` bundles gates 8, 11, 12, 13 *and* the §5.6 S0 spike. S0 is a
  spike, not a task acceptance, and it cannot run on a container host (F1). A single task
  file whose acceptance command cannot pass anywhere is worse than no file.

These are the kind of contradiction constraint 11 names, so I stopped rather than writing 16
files with invented section numbers and gate references.

## Task 1 — v1.4 final written

`docs/BLUEPRINT.v1.4.md`: 1,826 lines, §0–§8 = **9**, sha256
`c0575622ccb80809db2983b13f1d407347f1927671bb7cfb50190d553bb7eb89`. Draft hash verified
unchanged after the write (`5f46e7b3…aea3`).

F1 applied properly this time: the draft only had a gate-0 mention; v1.4 final adds a
**§2.5 startup prerequisite gate** with the four probe lines, the `E_PREREQ_MISSING`
diagnostic template, gates 11/12/13 declaring their prerequisite inline, and S0 recording
`EACCES` as **FAIL**, not NOT RUN. `grep -c E_PREREQ_MISSING` → **7**.

F2 was already in the draft as prose; v1.4 final restates S2 as five numbered dimensions
including "explicit-absent vs explicit-empty must produce different bytes, and that is itself
an assertion", and the violation target `proto/ultron/v1/tool_call.proto` now carries
**3** `optional string` fields [VERIFIED].

Editorial: changelog rows were `1.0,1.1,1.2,1.4,1.3` in the draft; re-sorted to
`1.0,1.1,1.2,1.3,1.4` with the 1.4 row reading `FINAL`. `(draft)` markers → 0.

## Task 2 — docs/PREREQUISITES.md

RUNTIME **6** items (R1–R6), BUILD **6** items (B1–B6), plus a preflight script and a remedy
cheatsheet. Each item carries purpose / verify command / failure mode. Measured verdicts for
this host are tabulated: **R1 fails (6.1 < 6.7), R2 fails (no Yama), R4 fails (EACCES),
R5 fails (no Wayland)**; R3 and R6 pass. Stated plainly: the host that authored v1.4 cannot
run ULTRON.

## Task 3 — TASKS/ NOT PRODUCED (constraint 11, blocker)

Four contradictions, all one-line decisions, written up in
`docs/AUDIT.v1.4.blockers.md`:

* **BL-1** §4.5 tool names (`echo.say`, …) vs §4.3 D3 permits (`internal.echo`, …) — no
  mapping anywhere; task 005 cannot name an action that both exist and is permitted.
* **BL-2** §2.6.3 cites "Phase 1 gate 15"; §5.1 ends at 14 and its first entry is numbered
  `0`. Task 004 must cite a gate.
* **BL-3** `006b` sits before `004` in §5.7 but after `006` in the requested file list.
* **BL-4** task 010 bundles gates 8/11/12/13 **and** spike S0; F1 makes 12–13 permanently red
  on a container, so that file can neither pass nor skip.

No `TASKS/` directory was created. No v1.5 either (constraint 6).

---

# Run 6 — 2026-12-05 — BL-5 ratified, v1.4.1 committed, S0 mechanism proven

## Commit

`2516878 docs: v1.4.1 (BL-1..BL-5) + TASKS/ Phase 1 scaffolding` — 19 paths:
17 `TASKS/*.md`, `docs/BLUEPRINT.v1.4.1.md`, `docs/AUDIT.v1.4.1.blockers.md`.
`docs/BLUEPRINT.v1.4.md` re-hashed after the commit: `b9c0d8b3…d33cb`, unchanged
[VERIFIED]. v1.4.1 is frozen; per the human ruling, no v1.4.2 and no further audit round.

**Phase 3 touch-up P3-1 logged** in `docs/AUDIT.v1.4.1.blockers.md`: §2.6.3 C6's anchor should
become "§2.5 startup preflight" once Phase 3 adds the real keyring probe. Not reopened in
v1.4.1.

## The environment finding that mattered

Run 5 recorded `seccomp(SET_MODE_FILTER, NEW_LISTENER) → EACCES` and concluded R4 fails and
S0 is unrunnable here. **Both were wrong** [VERIFIED by re-probe]:

```
child, after installing a cBPF filter:  NoNewPrivs: 1  Seccomp: 2  Seccomp_filters: 1
seccomp(NEW_LISTENER)                   -> listener fd, not EACCES
landlock ABI (syscall 444, VERSION)     -> 2      (6.1 => ABI 2, filesystem only)
```

The run-5 probe had a malformed `sock_fprog`. Consequences:

* **R4 now PASSES** on this host (`docs/PREREQUISITES.md` corrected).
* **R1 still FAILS**, and harder than recorded: Landlock ABI is **2**, not 3 — so no TCP
  `bind`/`connect` rights at all, and gate 13's `socket(AF_INET, SOCK_DGRAM)` denial cannot be
  delegated to Landlock here.
* **R2 fails, R5 fails**, unchanged.

## S0 — PARTIAL PASS

`docs/spikes/s0_addfd_probe.c` (gcc only, no Rust) runs the real mechanism end to end:

```
child allow connect -> 10   (injected fd, kernel-substituted return value)
child writes 2 bytes on the injected fd
child deny  connect -> -1 errno 13 (EACCES)
sup  ADDFD(SEND)    -> rc=10
sup  NOTIF_SEND(-EACCES) -> 0
S0 RESULT: PASS (0 failures)
```

`NOTIF_SEND` return values are honoured on this kernel (a `gettid` notification answered with
`val=4242` made `gettid` return 4242), so the deny leg is a real denial. `FLAG_CONTINUE` is
not used anywhere. Recorded as **PARTIAL PASS** in `docs/spikes/S0.md`, because the Rust
implementation — `seccompiler`, `tokio`, fd lifetime, a supervisor that blocks in
`NOTIF_RECV` — is still NOT RUN. No Rust numbers invented, no Rust spike claimed.

## S1 / S2 / S3 — still NOT RUN

Unchanged and honestly so: no `cargo`/`rustc`, `crates.io` and `static.rust-lang.org`
unreachable (`000`), `protoc` absent. `python3` 3.11.2 is present but the Python half of a
cross-language parity spike proves nothing without the Rust half.

## Next

Provisioning, not authoring: a Linux 6.7+ host with Wayland, then `cargo` + `protoc`, then
S0 in Rust, then S1–S3, then `TASKS/001`. The one host-level item worth carrying forward is
that **gate 12's runner must install seccomp filters `NEW_LISTENER`**; probe it before the
suite, never inside it.

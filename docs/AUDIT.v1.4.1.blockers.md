# AUDIT — v1.4.1 blockers (round 24)

Status: **CLOSED. BL-5 RATIFIED by human decision, 2026-12-05. v1.4.1 is frozen; no v1.4.2,
no further audit round.**

BL-1 … BL-4 were closed by human decision D4 … D7 and are recorded closed below. BL-5 was
found while applying D5, not before it, and is logged here as constraint 10 requires.

---

## Closed by decision

| ID | Defect in v1.4 | Closed by | Where |
|---|---|---|---|
| BL-1 | §4.3 D3 permit used `internal.echo` / `internal.transcribe` / `internal.speak` / `internal.summarize`, names that do not exist in §4.5 (which calls itself "the complete, authoritative list"). Task 005 would have been unwritable: Cedar matches action entities exactly, there is no mapping layer. | **D4** | §4.3 permit, §8 item 3, `TASKS/005` |
| BL-2 | §2.6.3 C6 cited "Phase 1 gate 15"; §5.1 had no gate 15. | **D5** (partially — see BL-5) | §5.1 gate 15 |
| BL-3 | §5.7 said `006b` must come "before 004", contradicting both the dependency (006b needs 003's types) and the label. | **D6** | §5.7 |
| BL-4 | Task 010 bundled Landlock (gates 8, 11) with the `connect(2)` supervisor (gates 12, 13, S0) — two independent subsystems, two different kernels' worth of prerequisites. | **D7** | `TASKS/010`, `TASKS/010b` |

---

## BL-5 — RATIFIED (fix applied as option 1, 2026-12-05)

**Severity:** documentation-level, but it re-opens the exact class of defect BL-2 was raised
for. Not a security defect; no code depends on it yet.

**Statement.** D5 defines the new gate 15 as crypto-shred **schema** shape (keyring columns,
`beliefs.crypto_key_id`, `state` CHECK admitting `'PURGED'`, `proposition_ciphertext` BLOB NOT
NULL). The v1.4 sentence at §2.6.3 C6 reads:

> If libsecret is unavailable … the worker exits once with `E_KEYRING_UNAVAILABLE` … and
> **does not** restart-loop. **Phase 1 gate 15 asserts exactly that.**

Gate 15 as defined by D5 asserts nothing of the kind — it is a `PRAGMA`/`sqlite_master` check
against a schema, with no keyring, no supervisor and no process involved. So BL-2 is only
half-closed by D5: the *number* now exists, but the *sentence that cites it* still points at a
gate that does not test it. Left alone, v1.4.1 would ship a cross-reference that is
demonstrably false — the same contradiction, in a new seat.

**Options.**

1. **(applied, pending ratification)** Retarget the sentence at the Phase 1 **preflight**
   (the keyring probe is one of its startup probes), fall back to **§5.1 gate 1**'s startup
   assertion where a numeric gate is demanded, and annotate the correction inline as
   `<!-- v1.4.1: D5 -->`, with the changelog row reading "gate 15 added (§2.6.3 keyring
   attribution corrected, BL-5)".
2. Revert the sentence to v1.4 verbatim and leave a `TODO` — honest, but ships a known-false
   cross-reference, which the repo's "zero means zero" rule exists to prevent.
3. Instead widen gate 15 to also assert the `E_KEYRING_UNAVAILABLE` exit — rejected here: it
   contradicts D5's "schema-level only" wording and would put a behavioural test in Phase 1
   that Phase 3 gate 5 already owns a stronger version of.

**Why option 1 and not a halt before editing.** Editing was unavoidable to make v1.4.1
internally consistent with D5, and the edit is confined to the one sentence that D5 invents a
conflict with. It is disclosed here in full rather than folded silently into the patch. **No
v1.4.2 was created and nothing was committed**; if the human prefers option 2 or 3, the change
is a single-sentence revert in `docs/BLUEPRINT.v1.4.1.md` at §2.6.3.

**Evidence.**

```
docs/BLUEPRINT.v1.4.md:694      ... does not** restart-loop. Phase 1 gate 15 asserts exactly that.
docs/BLUEPRINT.v1.4.1.md:695    ... (BL-5):** v1.4 pointed at "Phase 1 gate 15", which did not exist ...
grep -c 'Phase 1 gate 15' docs/BLUEPRINT.v1.4.1.md   -> 1   (inside the correcting annotation only)
sed -n '/### §5.1/,/### §5.2/p' docs/BLUEPRINT.v1.4.1.md | grep -c '^15\.'  -> 1
```

**Secondary observation, not raised as a blocker.** `policy/ultron-base.cedar` is the run-22
draft and contains **no** internal-scheme permit at all (`grep -c internal` → 0), so D4's
rename is not a rename in that file; `TASKS/005` says "the permit is added here, not merely
renamed" and lists the file as *modify*. The §8 item 3 text ("as written in §4.3") remains true
of the blueprint, so this is a task-005 fact, not a blueprint contradiction. Flagged because
the Task-1 check "the four new action names appear in `policy/ultron-base.cedar` = 4" is **1**
(the §4.5 vocabulary echoed in a header comment), not 4.

---

**Human ruling.** "BL-5 is real — §2.6.3 cited gate 15 for behavior gate 15 doesn't test,
which would have shipped a contract that lies about its own test coverage. The agent's
retargeting is directionally correct." Option 1 stands; no revert, no widened gate 15.

---

## Phase 3 touch-up register

Findings parked for Phase 3 that are **not** reopened in v1.4.1. This list is the only
sanctioned place for them; the blueprint is frozen.

| # | Item | When | Owner |
|---|---|---|---|
| P3-1 | §2.6.3 C6 currently anchors the `E_KEYRING_UNAVAILABLE` non-restart behaviour at "§5.1 gate 1's startup assertion". Gate 1 is a runtime latency test, not a preflight, so the anchor is indirect. When Phase 3 adds the real keyring probe, the sentence should read **"§2.5 startup preflight"**. | Phase 3, alongside the keyring probe | memory worker |

Deliberately not done now: editing the sentence again would reopen v1.4.1 for a
precision improvement, and the current wording is true (gate 1 does assert startup success),
just less direct than it will be.

---

## Session outcome

Five audit rounds, each smaller: **17 → 10 → 2 → 4 → 1**. Closed across them: a Faraday-class
`connect(2)` TOCTOU (C3), a sandbox that reports success while the worker holds open network
(B3), a proto3 presence bug that would have silently invalidated spike S2 (F2), a
`VACUUM`-blocks-single-writer contradiction (C8), and this cross-reference lie about test
coverage (BL-5).

The loop is closed. From here every defect is a **code** defect: fix it in code, record it in
a §7 changelog row, do not produce v1.4.2, do not run another audit. **The document is frozen
at v1.4.1; the code is the source of truth for what works.**

Next action is provisioning, not authoring: a Linux 6.7+ host with Wayland (§PREREQUISITES
R1/R2/R4/R5 all fail on the current machine), then S0.

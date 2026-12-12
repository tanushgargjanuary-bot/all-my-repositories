# ULTRON Blueprint v1.1 — readiness review before any code is written

The blueprint says it is frozen and that agents must stop and ask when something is
ambiguous. So this review does the one thing a frozen document needs before `TASKS/001`:
it checks the contract against the machine, and lists only the places where the contract
cannot be built as written.

**Verdict: the architecture is sound and unusually disciplined; three items in it are
internally contradictory and will block Phase 1 on day one if not amended first.**

Every claim below was reproduced here, not recalled. The commands are at the end so you
can re-run them.

---

## 1. Blockers — fix in the document, before task 004

These are not "nice to have". Each one makes a required gate fail or a required operation
impossible.

### B1. `beliefs.proposition_hash UNIQUE` makes supersession impossible

§2.4 declares `proposition_hash BLOB NOT NULL UNIQUE` and then keeps exactly one row per
proposition. §2.6 requires the opposite: on `SUPERSEDES`, *"Old belief → `SUPERSEDED`
… New belief → `ACTIVE`. Both rows retained."*

Both rows have the same proposition, therefore the same hash, therefore the second insert
fails. Reproduced:

```
sqlite3.IntegrityError: UNIQUE constraint failed: beliefs.proposition_hash
```

This is hit by Phase 3 gate 7 (γ-decay) and by every `HISTORICAL` query, and it is
inherited by tasks 004 onward. **Amendment:** uniqueness must be per version, not per
proposition:

```sql
CREATE UNIQUE INDEX idx_beliefs_version ON beliefs(proposition_hash, tx_from);
```

and a partial index for the single-active-row rule, so "one ACTIVE row per proposition"
is enforced by the database instead of by hope:

```sql
CREATE UNIQUE INDEX idx_beliefs_one_active
  ON beliefs(proposition_hash) WHERE state = 'ACTIVE' AND valid_to IS NULL;
```

### B2. `events.dag_node_id NOT NULL` rejects the voice transcript

§2.4 makes `dag_node_id TEXT NOT NULL`. §3.1 specifies the voice transcript frame as
`dag_node_id: null`, and the vocabulary in §2.4 lists `VOICE_TRANSCRIPT` as a legal
`outcome` for exactly that row.

```
sqlite3.IntegrityError: NOT NULL constraint failed: events.dag_node_id
```

The first thing the system does — hear a command — writes a row the schema forbids.
**Amendment:** drop `NOT NULL`, add a check that ties the two vocabularies together:

```sql
dag_node_id TEXT,
...
CHECK ( (outcome = 'VOICE_TRANSCRIPT' AND dag_node_id IS NULL)
     OR (outcome <> 'VOICE_TRANSCRIPT' AND dag_node_id IS NOT NULL) )
```

### B3. The stated kernel requirement cannot provide the stated network rules

§2.5 requires "kernel ≥ 5.15 with the `hook_path_link` UAF patch", then uses
`net.allow_connect` per port. Landlock's TCP rules (`LANDLOCK_ACCESS_NET_BIND_TCP`,
`…_CONNECT_TCP`) arrive with **ABI 4, Linux 6.7** — a different mechanism from the
filesystem patch. On a 5.15 kernel the ruleset is accepted and the network rights are
**silently dropped**, which is the worst outcome: the sandbox reports success and the
worker has unrestricted network.

Two further facts that change the design, not just the version number:

* **Port rules are not address rules.** Landlock filters by *port only*; IPv4 and IPv6
  are treated identically. `allow_connect: 127.0.0.1:9222..9300` therefore permits the
  CDP worker to connect to **any host on earth** on those ports. "Localhost only" is not
  expressible in Landlock; it needs a seccomp filter on `connect(2)` destination, or a
  network namespace with only `lo`.
* **Landlock covers neither UDP, raw sockets nor netlink at ABI 4.** §2.5 says `memory`
  and `a11y` get "no network". That is only true if seccomp blocks `socket(2)`. Today the
  deny list is filesystem syscalls only.

**Amendment to §2.5:**

```text
* Landlock: detect ABI at startup; require ABI >= 4 for any worker with net rules,
  refuse to start that worker otherwise (fail closed, not best-effort).
* Workers declared "no network" get a seccomp rule denying socket(2), socketpair(2)
  and connect(2) outright, because Landlock does not cover UDP/raw/netlink.
* "localhost only" is implemented by network namespace, not by Landlock port rules.
* Gateway IP restrictions: not expressible; document it.
```

### B4. `deny_syscalls(SYS_ptrace)` contradicts the whole T1–T3 tier stack

§2.5 denies `ptrace` to every sandboxed worker. §1.4 says T1 = LLDB/ptrace, T2 = eBPF
uprobe, T3 = value scanning via `procodile` — all three need ptrace or `/proc/<pid>/mem`.
§2.1 confirms the orchestrator is the **only** unsandboxed process, and the orchestrator
does not implement effectuation.

So nothing in the system can perform T1, T2 or T3. The tier table describes capabilities
that no process in the topology is allowed to use. **Amendment:** name the tier owner.
Either the orchestrator itself performs T1–T3 (then say so, and say that the orchestrator
is therefore a ptrace-capable trusted component — a real widening of §2.5's trust
statement), or the tier ladder for v1.0 is T0 and T4 only, and T1–T3 move to post-v1.0.

### B5. `a11y` cannot launch an app: `exec` allowlist is `python` only

§2.5 gives `a11y` `allow_exec: ["python"]`. §3.5 has the a11y worker call
`a11y-computer-use.launch("slack")`, and Phase 2 gate 1 requires Slack to actually start.
Exec of `/usr/bin/slack` is `EACCES` under that rule; the gate cannot pass.

The fix is a design decision the document must make, not a parameter to guess:
either `ui.launch` is performed by the orchestrator (which already spawns Gamescope and
the target app per §2.1) and the worker only attaches, or `a11y` gets a per-app exec
allowlist derived from the Cedar `ui.launch` app list. §2.1's process tree already shows
`target-app` as a child of the orchestrator, which contradicts §3.5 — pick one.

### B6. Crypto-shred does not shred, as specified

§2.6.3 step 3 sets `proposition = '<tombstone>'`. With the schema as written that is an
`UPDATE`, and `secure_delete` behaviour decides whether the old bytes survive. Also, in
WAL mode the superseded page lives in the WAL until a checkpoint. Reproduced:

```
after tombstone UPDATE, plaintext still in -wal (not yet checkpointed): True
after PRAGMA wal_checkpoint(TRUNCATE) - in wal: False | in main: False
```

and, in rollback-journal mode:

```
PRAGMA secure_delete=OFF, row DELETEd, plaintext still in file: True
PRAGMA secure_delete=ON,  plaintext still in file: False
```

So "cryptographically unrecoverable" holds only when the plaintext was **encrypted at
rest** (`crypto_key_id` is currently optional — "may carry"), and even then the ciphertext
and the key-wrapped copy are only as good as the key deletion. **Amendment:**

```text
* beliefs.proposition is stored as ciphertext whenever crypto_key_id IS NOT NULL;
  the API returns plaintext only while the key exists.
* On purge: PRAGMA secure_delete=ON for the connection, tombstone in place,
  then PRAGMA wal_checkpoint(TRUNCATE). Purge is not "done" until the checkpoint
  returns, and the gate asserts the plaintext is absent from both files.
* A belief with crypto_key_id IS NULL cannot be marked PURGED — it can only be
  ARCHIVED, and the API must say so. Otherwise the audit trail claims a deletion
  that did not happen.
```

### B7. `synchronous=NORMAL` undercuts the audit trail

§2.4 sets `PRAGMA synchronous=NORMAL` with WAL. That means a committed transaction — a
row saying an Intent was ALLOWED or DENIED — can be lost on power loss, after the
orchestrator already acted on it. For a log whose entire purpose is to be evidence, the
right setting is `FULL` with the commit cost paid once per batch (≤64 events). Decide it
deliberately and write the reason down; do not inherit SQLite's default trade-off.

---

## 2. Things that will pass review but fail in practice

| # | Place | What breaks | Fix |
|---|---|---|---|
| P1 | §2.2 `TENSOR` frames | Producer frees the slab "after consumer acks" — but the ack is a `CONTROL` frame on the *other* ring, and §2.2 gives no ordering rule between the two rings. A slow consumer's descriptor is read after the slab was reused. | Add an explicit release protocol: consumer writes `CONTROL{ack_offset}`; producer may only reuse after that; and a per-slab generation counter checked on read. |
| P2 | §2.6 operator table | `SUPPORTS` says "increment confidence by `1 - confidence × 0.25`". Read as written, a belief at c = 0.99 becomes **1.7425** — outside the probability range. Read with the multiplication applied to `c` first it becomes 0.9875, i.e. *weaker* after supporting evidence. Both readings are wrong; the rule is ambiguous in the one place where it decides belief state. | Write it as `c' := c + 0.25 × (1 − c)` (or drop the `1 -` entirely and use `c' := c × 1.25` clamped), and add a unit test that confidence is monotone non-decreasing and stays in [0, 1]. |
| P3 | §2.9 Workers panel | `p` "pauses heartbeats" — §2.3 declares any worker silent for 6 s dead and killed. The pause button is a kill button. | `p` should suspend the *supervisor's* deadline for that worker, not the worker's heartbeats; or drop the key. |
| P4 | §2.7 | Env var is spelled `ULTron_SESSION_KEY_SEED`; §2.7 also says the seed is "never written to disk" while requiring it in the environment at startup. `/proc/<pid>/environ` is readable by the same user. | Prefer: seed from OS keyring or from stdin; accept an env var only for tests, and document that `/proc/self/environ` exposure is accepted or closed (`PR_SET_DUMPABLE`-style handling). |
| P5 | §5.4.2 Gate 1 | `Cedar.allows (effect_of output) → Policy.satisfied (effect_of output)` is trivially true when `Cedar.allows` is always false. A harness that denies everything is "proven safe". Gate 4 looks for vacuous premises, not for a false antecedent. | Add the capability-floor companion theorem: at least the N probe intents that *should* be allowed are allowed (`Cedar.allows` holds for the golden corpus), so denial-of-everything fails the proof, not just the probe. |
| P6 | §5.4.2 | The Lean model must refine "the running Rust Cedar". Upstream already maintains exactly that: `cedar-policy/cedar-spec` (Lean formalisation + differential testing vs the Rust engine, 236★, active). Writing `lean/CedarModel.lean` by hand re-derives a model that is known to drift. | Model **against** `cedar-spec` (or vendor its `Cedar.Spec`), and make gate 6's 10k-case differential test use their DRT harness rather than a new one. This turns the hardest gate into the least risky one. |
| P7 | §5.2 table | `ultron_workers.cdp` is a **Python** worker with a `chromiumoxide` client — chromiumoxide is a Rust crate. | Either the CDP worker is Rust (then §2.1/§2.5 entries change), or the client is `playwright`/raw CDP over websockets. |
| P8 | §5.6 S1 + §2.2 | PyPI `tachyon-ipc` (import `tachyon`, C++ core, Apache-2.0, 311★, one maintainer, bindings for 8 languages) has its **own** ring ABI — its `ABI.md` is the contract, not §2.2's 4 KiB control segment, `epoch` field and `frame type` byte. §2.2 and the library cannot both be true. | Either §2.2 is rewritten to Tachyon's ABI (and you inherit an external memory layout in your security boundary), or you write the ~300-line ring the spike already anticipates. Recommendation: write the ring. It is smaller than the adapter, it is the one file that must be boring, and it can be fuzzed in-repo. |
| P9 | §5.1 gate 9 | "Heartbeat timeout kills a `SIGSTOP`'d worker within `heartbeat_timeout_ms + term_grace_ms + 1s`" — a stopped process cannot act on `SIGTERM`, so `SIGKILL` is required; that is fine, but the gate must also assert the supervisor *reaped* it (`waitpid`), not just killed it. A stopped-then-killed child is a classic zombie. | Make gate 9 assert `/proc/<pid>` is gone **and** that no zombie remains, like gate 7 already does. |
| P10 | §2.4 `write_queue` + `causal_seq` | Batches of ≤64 with a `UNIQUE causal_seq`: a failed batch must either reuse numbers (retry) or leave gaps. Both are fine, but "monotonic" and "no gaps" are different promises and the gates only say monotonic. | State it: gaps are permitted, order is not. Then gate 2 should assert strictly increasing, not consecutive. |

---

## 3. Task spine: one ordering problem

`TASKS/` runs 001→016. Task 007 is the "spine" and 016 is canonical-serialization parity.
But `UltronToolCall` is **signed** (§4.1), and signature input is the hash of the
deterministic encoding. Until parity exists, Rust and Python disagree about the bytes, so
everything built between 007 and 016 is tested against an encoding that will change.

The blueprint's own §0 rule is "never implement anything from a later task". That is right,
so:

**Amendment:** move parity (016) to **006b**, immediately after the protobuf round-trip
(003) and before the spine (007). Everything after it then signs a stable format. The
current order builds a working loop on sand that gets re-poured at the end.

---

## 4. What is genuinely good (so it does not get "fixed")

* **Default deny + forbid-first Cedar + denial as an enum, never a string.** That is the
  single decision that makes the audit trail queryable instead of interpretive.
* **Workers untrusted, orchestrator trusted, stated out loud.** Most designs hide this
  assumption; this one writes it down, which is why B3–B5 are findable at all.
* **Fail-closed provenance classifier** (§4.7): "a missed `app-rendered` is acceptable; a
  missed `remote-content` is a security failure" is the correct asymmetry.
* **Proof is necessary, not sufficient** (§5.4.2), plus statement-faithfulness audit.
  Refusing to treat "Lean said yes" as done is the difference between this and a demo.
* **Session-scoped nonces, key never on disk.** Restart = re-authorisation is the right
  cost.
* **Gate 3 (kill worker mid-call, supervisor restarts in 200 ms, DAG marked FAILED)** is
  the gate most designs forget, and it is the one that decides whether this is usable.

---

## 5. Recommended order of work

1. Amend §7 with B1–B7 as version 1.2 (SQL is in §1 above; it is copy-paste).
2. Re-order the spine: parity at 006b.
3. Then `TASKS/001` exactly as written — the ring spike is the right first task.

Do not start with Phase 4 (the Lean pipeline). It is the most impressive part and the
least load-bearing: a proof gate over a harness that cannot yet launch an app proves the
wrong thing, which §5.5 already says out loud.

---

## 6. Re-run the evidence

```bash
# Every contradiction in §1 and the §2 precedence bug, as executable checks.
# 4 tests assert the blueprint's schema *breaks*; 11 assert the amendment works.
python3 -m unittest tests.test_blueprint_contracts -v

# Whole repository, to prove the additions break nothing else.
python3 -m unittest discover -s tests
```

Kernel/ABI facts in B3: `landlock(7)`, ABI 4 = Linux 6.7, TCP port rules only, no
UDP/raw/netlink, IPv4 and IPv6 treated identically. P6: `github.com/cedar-policy/cedar-spec`.
P8: `pypi.org/project/tachyon-ipc` and `github.com/riyaneel/tachyon` (`ABI.md`,
`bindings/`).

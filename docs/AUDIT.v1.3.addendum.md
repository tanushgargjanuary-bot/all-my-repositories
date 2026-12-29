# AUDIT v1.3 — addendum (findings against v1.3)

Two findings were raised while merging and spiking. Neither contradicts D1/D2/D3; both are
recorded here because the gate rule is "no new findings, or log and fail", and suppressing
them to reach a green gate is the one thing this chain exists to prevent.

Labels: [VERIFIED] executed or read from disk; [INFERRED] reasoned only.

---

## F1 — Gates that need `seccomp(2)` cannot run in a restrictive container, and nothing in
the contract says so — **major** [VERIFIED]

**Mechanism.** v1.3 makes `connect(2)` supervision the core of its network enforcement (B3,
C3, D1) and puts it behind Phase 1 gates 12–13 and spike S0. All of those require installing
a seccomp filter. The probe on this host:

```
$ uname -r                       6.1.158+
$ grep -c 'SECCOMP_IOCTL_NOTIF_ADDFD|SECCOMP_ADDFD_FLAG_SEND' /usr/include/linux/seccomp.h
2                                (API present in uapi headers)
$ seccomp(SET_MODE_FILTER, FLAG_NEW_LISTENER, prog)   # via ctypes
fd=-1 errno=13 (EACCES)
```

`EACCES`, not `ENOSYS`: the kernel knows the request and refuses it. This sandbox's container
profile denies filter installation. The consequence is not "S0 is inconvenient here" — it is
that **a CI runner with a default Docker seccomp profile will make gates 12, 13 and S0
unrunnable**, and a skip in a container is indistinguishable from a pass in a summary table
unless the contract forbids skipping.

**Proposed fix (applied in v1.4.draft):** each gate and spike that needs a privileged
facility must declare its prerequisite and must **FAIL, not SKIP**, when the probe shows the
facility is absent. Add the probe (`seccomp` install round-trip) to the startup preflight
that already checks Landlock ABI and Yama.

## F2 — S2's "field presence" variants are not expressible against the draft proto — **minor** [VERIFIED by reading the proto]

**Mechanism.** S2 requires 1000 variants varying "field presence". In
`proto/ultron/v1/tool_call.proto`, `Intent.dag_node_id` and `Intent.parent_intent_id` are
plain proto3 `string`s, which have **implicit presence** (an empty string and an absent field
serialize identically). A generator cannot produce "present but empty" for them, so the
variant space silently loses two dimensions and the count of 1000 is arbitrary rather than
meaningful.

**Proposed fix (applied in v1.4.draft):** §4.1 declares which fields carry explicit presence
(`optional` keyword) — at minimum `dag_node_id`, `parent_intent_id`, `rationale` — and S2's
criterion states it varies explicit-presence fields plus repeated fields, with the implicit
ones covered by value variation only.

---

## Not findings (checked, then dismissed)

* **Three editorial defects in `v1.3.draft.md`** (a stray `End of Blueprint v1.2 (proposed)`
  line inside §8, changelog rows ordered 1.0/1.2/1.1, and a stale "(draft)" footer) were
  fixed during the merge, before `v1.3.md` existed. They are recorded in
  `docs/SESSION_LOG.md` (run 4, Task 1), not as findings: an artifact that never shipped is
  not a finding against the artifact that did.
* **D3's permit has no provenance clause** (so `EPISTEMIC_INVESTIGATION` may call
  `internal.echo`). Checked deliberately: it is a no-op echo, and the decision recorded in
  §8 item 3 states the consequence. Not a finding; a documented property.
* **`migrations/001_init.sql` is still `secure_delete=OFF` by default** unless the worker sets
  the pragma. §2.6.3 mandates the pragma per connection and §2.4 documents it; the migration
  file intentionally does not set connection pragmas. Not a finding.

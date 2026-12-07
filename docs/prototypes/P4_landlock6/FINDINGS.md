# P4 — Landlock ABI 6: abstract-Unix-socket and signal scoping

**Status: NOT RUN — kernel 6.1.158+ < 6.12 required.** Probe compiles and its
prerequisite gate was executed here.

| Field | Value |
|---|---|
| Question | At ABI 6, can a sandboxed child be stopped from connecting to abstract-Unix sockets and from signalling processes outside its domain? |
| Verdict | **NOT RUN** |
| Missing dependency | kernel 6.12+ (ABI 6). Host reports `6.1.158+`, **Landlock ABI 2** [VERIFIED]. |
| Probe | `probe.c` — self-contained, gcc only |
| Check command | `uname -r` then `gcc -O2 -o probe probe.c && ./probe` |

## What was verified here [VERIFIED]

```
$ gcc -O1 -Wall -Wextra -o probe probe.c     # builds clean
$ ./probe
landlock ABI = 2
PREREQ MISSING: kernel 6.1.158+ / ABI 2 < 6 — need kernel 6.12+ for
  LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET and LANDLOCK_SCOPE_SIGNAL
EXIT=2
```

Exit **2** is the prerequisite failure, distinct from 1 (a probe failed) and 0 (pass), so
"kernel too old" cannot be read as a behavioural finding.

## What the probe does on a 6.12+ host

1. Reads the ABI. Below 6 it stops — it never attempts a scoped ruleset on a kernel that
   cannot accept one.
2. Creates a ruleset handling **no** fs/net rights but with
   `scoped = LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET | LANDLOCK_SCOPE_SIGNAL`, applies it with
   `no_new_privs` + `restrict_self`.
3. **Probe 1** — binds an abstract socket outside the domain, then connects to it from inside;
   expects `EACCES`/`EPERM`.
4. **Probe 2** — forks an "outside" process *before* sandboxing an inner child, then has the
   inner child `kill(outside_pid, 0)`; expects `EACCES`/`EPERM`.

Both probes use a real syscall and a real errno. Neither uses a mock.

## Why this matters for v2.0 (not a v1.4.1 defect)

ULTRON's `subos` sandbox (§2.5) currently relies on **Yama** (R2) to confine `ptrace`, and on
a `socket(AF_INET)`/`connect(2)` seccomp filter (§5.1 gates 12–13) for network. Neither covers:

* **abstract-Unix-socket** IPC, which has no filesystem path and therefore cannot be
  allowlisted by Landlock's fs rules at ABI ≤ 3 — two workers can talk over an abstract name
  the supervisor never sees;
* **cross-domain signals**, where a sandboxed worker can `kill` any pid it shares a uid with.

ABI 6 addresses both at the LSM layer. That is a scope question for v2.0: if the kernel floor
moves to 6.12, §2.5 could delegate signal scoping to Landlock instead of relying on Yama, and
abstract sockets stop being an invisible channel. **Not a blocker** — §2.5's threat model does
not currently claim either property.

## Non-findings

No claim about whether ABI 6's scoping actually works, what the performance cost of a scoped
ruleset is, or whether 6.12 is available in the target distro. Nothing here changes v1.4.1.

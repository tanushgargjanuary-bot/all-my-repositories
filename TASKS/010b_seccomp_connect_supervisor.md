# Task 010b — `connect(2)` supervisor (`ADDFD`), never `FLAG_CONTINUE`

## Goal

Enforce the network allowlist by *injecting* a socket rather than by validating one: the
supervisor receives the `connect(2)` notification, decides on (address, port), and — if
allowed — opens and connects the socket itself, passing the connected fd back with
`SECCOMP_IOCTL_NOTIF_ADDFD` + `SECCOMP_ADDFD_FLAG_SEND`. `SECCOMP_USER_NOTIF_FLAG_CONTINUE` is
forbidden for `connect(2)`; that is the whole point of the task.

REQUIREMENTS: PREREQUISITES R1 (kernel 6.7), R2 (Yama), R4 (seccomp filter install
permission). E_PREREQ_MISSING on failure.

## Authorized blueprint sections

- §2.5 (`connect(2)` supervisor; forbidden `FLAG_CONTINUE`; socket-family filter per worker)
- §5.1 gates 12 and 13
- §5.6 S0 (the spike this task depends on)
- §5.7 task 010b

## Files

- `crates/ultron-ipc/src/notify/mod.rs` (create)
- `crates/ultron-ipc/src/notify/connect.rs` (create — notify loop + `ADDFD`)
- `crates/ultron-ipc/tests/connect_policy.rs` (create)
- `tests/phase1/gate_12.sh` (create)
- `tests/phase1/gate_13.sh` (create)
- `tests/phase1/prereq_probe.sh` (create — the R1/R2/R4 probes, failing with
  `E_PREREQ_MISSING`)

## Dependencies

- `seccompiler` (or `libseccomp` bindings) — must expose `SECCOMP_IOCTL_NOTIF_ADDFD`
- `nix` (`socket`, `connect`, `send_fd` helpers)

## Acceptance

- `bash tests/phase1/prereq_probe.sh` first: absent R1/R2/R4 exits non-zero with
  `E_PREREQ_MISSING` naming the capability. Gates 12 and 13 then report **FAIL**, never SKIP.
- `bash tests/phase1/gate_12.sh` — `connect(1.1.1.1:11434)` from the `voice` group returns
  `EACCES`; `connect(127.0.0.1:11434)` succeeds; `connect(127.0.0.1:22)` returns `EACCES`.
  Asserts the worker never issued a successful raw `connect(2)` (notification counter).
- `bash tests/phase1/gate_13.sh` — `socket(AF_INET, SOCK_DGRAM, 0)` in `memory` returns
  `EACCES` (Landlock covers no UDP at ABI 4).
- `cargo test -p ultron-ipc connect_policy` — denied targets never yield an fd; the injected
  fd is readable and writable from the worker side.
- Gate references: **§5.1 gates 12 and 13**, **§5.6 S0** (run the spike before this task; if
  S0 recorded `E_PREREQ_MISSING`, this task does not start).

## Do not

- Do not modify any file not listed above
- Do not add dependencies not listed above
- Do not refactor existing modules
- Do not read or implement any other `TASKS/` file

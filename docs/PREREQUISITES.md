# PREREQUISITES — what a real host must have

Install-time document for `docs/BLUEPRINT.v1.4.md`. Every item states **what it is for**, the
**exact command that verifies it**, and the **failure mode** when it is missing. The
orchestrator's startup preflight (`§2.5`, F1) checks the RUNTIME group and exits with
`E_PREREQ_MISSING` naming the first one that fails.

Labels: **[VERIFIED]** measured on the machine that produced this document;
**[REPORTED]** from the blueprint; **[INFERRED]** reasoned, not measured.

Kernel baseline on the authoring host: `6.1.158+`. It satisfies **none** of the RUNTIME
group except the last two — see the table at the end.

---

## Probe discipline

Every R-item must be verified with its own dedicated probe on the target host. Do not inherit
measurements from another host. The R4 finding in v1.4.1's initial `PREREQUISITES.md` was
retracted because a malformed probe reported a host failure that did not exist. Assume every
measurement is wrong until the probe on the target host agrees.

Corollaries, each earned:

* **A one-line shell check is not a probe.** `uname -r` cannot see the Landlock ABI; a
  `seccomp()` return of `0` cannot show that a listener fd exists. Both were the shape of the
  two defects found so far.
* **Probe the negative case too.** A probe that only shows the happy path cannot tell
  "supported" from "silently ignored".
* **`EACCES`/`EPERM` from a syscall is a statement about the caller's profile, not about the
  kernel.** Before declaring a capability missing, confirm the probe itself is well-formed —
  wrong struct sizes surface as permission errors, not type errors.
* **Record the raw output**, not a paraphrase, and re-run the probe after any host change.

---

## RUNTIME — the orchestrator refuses to start without these

| # | Requirement | Purpose | Verify | Failure mode |
|---|---|---|---|---|
| R1 | **Linux kernel ≥ 6.7, Landlock ABI ≥ 4** | `LANDLOCK_ACCESS_NET_BIND_TCP` / `…_CONNECT_TCP` exist only from ABI 4. v1.1's "≥ 5.15" was wrong; on older kernels the rights are **silently dropped**, giving a sandbox that reports success with open network. | compile and run `probes/r1_landlock_abi.c` (below) → `R1 OK`; the `uname` check alone is insufficient | `E_PREREQ_MISSING landlock-abi: got 2, need >= 4`. Networked workers refuse to spawn. |
| R2 | **Yama LSM**, `ptrace_scope ∈ {1,2}` | After B4 removed `SYS_ptrace` from the global deny list, Yama is the only thing restricting `subos` to its descendants. | `cat /proc/sys/kernel/yama/ptrace_scope` → `1` or `2`; `grep yama /sys/kernel/security/lsm` | `E_PREREQ_MISSING yama-ptrace-scope: absent`. No degraded mode (decision D2). |
| R3 | **seccomp-bpf with `ADDFD`** | D1's `connect(2)` supervisor injects a pre-connected fd with `SECCOMP_IOCTL_NOTIF_ADDFD` + `SECCOMP_ADDFD_FLAG_SEND`. | `grep -c 'SECCOMP_IOCTL_NOTIF_ADDFD\|SECCOMP_ADDFD_FLAG_SEND' /usr/include/linux/seccomp.h` → **≥ 1** | `E_PREREQ_MISSING seccomp-addfd: API not in uapi headers`. Gates 12–13 cannot run. |
| R4 | **Caller's profile allows filter installation** | The rights in R3 are useless if `seccomp(SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_NEW_LISTENER)` is denied. A default Docker profile denies it. | compile and run `probes/r4_seccomp_listener.c` (below) → `R4 OK`; it must report a **listener fd ≥ 0, `Seccomp: 2`, `Seccomp_filters: ≥ 1`** — a bare `seccomp() == 0` is not sufficient | `E_PREREQ_MISSING seccomp-listener: <reason>`. Gates 12–13 cannot run. |
| R5 | **Wayland compositor, Gamescope-compatible** | T4 effectuation and the "host cursor never moves" gate need `zwlr_virtual_pointer_v1` under Gamescope. X11 is explicitly unsupported (§1.5). | `echo $WAYLAND_DISPLAY`; `gamescope --version`; `wayland-info \| grep zwlr_virtual_pointer` | Phase 2 gates 1, 4 fail. Phase 1 is unaffected (no GUI). |
| R6 | **`/dev/shm` writable, > 32 MiB free** | Two 16 MiB rings per worker (§2.2) plus the tensor slab pool. | `test -w /dev/shm && df --output=avail -m /dev/shm \| tail -1` → **> 32** | `E_PREREQ_MISSING shm: 8 MiB available, need > 32`. Workers fail to allocate rings. |

**Minimum required: Landlock ABI 4.** Kernel 6.7 introduces ABI 4; a distro backport may carry
it on a lower kernel, and a `6.7` kernel with Landlock compiled out reports `ENOSYS`. The ABI
number is the requirement, the kernel version is only a proxy. Verified by probing the ABI
directly with `landlock_create_ruleset(NULL, 0, LANDLOCK_CREATE_RULESET_VERSION)`:

```c
/* probes/r1_landlock_abi.c — gcc -O2 -o r1_landlock_abi r1_landlock_abi.c && ./r1_landlock_abi */
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/syscall.h>
#ifndef __NR_landlock_create_ruleset
#define __NR_landlock_create_ruleset 444
#endif
#define LANDLOCK_CREATE_RULESET_VERSION (1U << 0)
int main(void) {
    long abi = syscall(__NR_landlock_create_ruleset, NULL, 0,
                       LANDLOCK_CREATE_RULESET_VERSION);
    if (abi < 0) {
        if (errno == ENOSYS || errno == EOPNOTSUPP) {
            printf("E_PREREQ_MISSING landlock-abi: not supported by this kernel\n");
            return 1;
        }
        printf("E_PREREQ_MISSING landlock-abi: probe failed (errno %d)\n", errno);
        return 1;
    }
    printf("landlock ABI = %ld\n", abi);
    if (abi < 4) {
        printf("E_PREREQ_MISSING landlock-abi: got %ld, need >= 4\n", abi);
        return 1;
    }
    printf("R1 OK (ABI 4+: NET_BIND_TCP / NET_CONNECT_TCP available)\n");
    return 0;
}
```

Authoring host output [VERIFIED]: `landlock ABI = 2` then
`E_PREREQ_MISSING landlock-abi: got 2, need >= 4`, exit 1. Note that kernel 6.1 corresponds to
ABI **2**, not 3 — the ABI does not track minor kernel versions one-for-one, which is exactly
why the version is probed rather than derived.

The check must verify three things, not one: the syscall returned a **listener fd**, the process
is now **`Seccomp: 2`** (filter mode), and **`Seccomp_filters: ≥ 1`**. A filter installed without
`NEW_LISTENER` returns `0`, leaves no listener, and would pass a naive `seccomp() == 0` test while
`ADDFD` remains impossible.

```c
/* probes/r4_seccomp_listener.c — gcc -O2 -o r4 r4_seccomp_listener.c && ./r4 */
#define _GNU_SOURCE
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
int main(void) {
    struct sock_filter f[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 0, 1),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
    };
    struct sock_fprog prog = { .len = 4, .filter = f };
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) {
        printf("E_PREREQ_MISSING seccomp-listener: PR_SET_NO_NEW_PRIVS: %s\n",
               strerror(errno));
        return 1;
    }
    int fd = syscall(__NR_seccomp, SECCOMP_SET_MODE_FILTER,
                     SECCOMP_FILTER_FLAG_NEW_LISTENER, &prog);
    if (fd < 0) {
        printf("E_PREREQ_MISSING seccomp-listener: seccomp(NEW_LISTENER): %s\n",
               strerror(errno));
        return 1;
    }
    unsigned int mode = 0, filters = 0;
    FILE *st = fopen("/proc/self/status", "r");
    char line[256];
    while (st && fgets(line, sizeof line, st)) {
        if (!strncmp(line, "Seccomp:", 8))         sscanf(line + 8, "%u", &mode);
        if (!strncmp(line, "Seccomp_filters:", 16)) sscanf(line + 16, "%u", &filters);
    }
    if (st) fclose(st);
    printf("listener fd = %d, Seccomp: %u, Seccomp_filters: %u\n", fd, mode, filters);
    if (mode != 2 || filters < 1) {
        printf("E_PREREQ_MISSING seccomp-listener: Seccomp=%u filters=%u "
               "(need 2 and >=1)\n", mode, filters);
        return 1;
    }
    printf("R4 OK (ADDFD-capable listener installable)\n");
    return 0;
}
```

Authoring host output [VERIFIED]: `listener fd = 3, Seccomp: 2, Seccomp_filters: 1` then
`R4 OK`. The v1.4.1 draft recorded `EACCES` here; that was a malformed `sock_fprog` in the probe
and was retracted — see `docs/spikes/S0.md`. This is the case Probe discipline exists for.

### RUNTIME on the authoring host [VERIFIED]

| Item | This host | Verdict |
|---|---|---|
| R1 kernel ≥ 6.7 | `6.1.158+` | **FAILS** (6.1 < 6.7; Landlock ABI **2**, measured — not 3) |
| R2 Yama | `/proc/sys/kernel/yama/ptrace_scope` absent; lsm = `capability,landlock,selinux` | **FAILS** |
| R3 `ADDFD` uapi | 2 matches in `/usr/include/linux/seccomp.h` | ok |
| R4 filter install | `seccomp(SET_MODE_FILTER, NEW_LISTENER)` → fd ≥ 0, `Seccomp: 2` | **PASSES** (re-measured run 6; the earlier `EACCES` was a malformed probe — see `docs/spikes/S0.md`) |
| R5 Wayland | no `$WAYLAND_DISPLAY` in this sandbox | **FAILS** |
| R6 `/dev/shm` | writable | ok |

**Conclusion: the host that authored v1.4 cannot run ULTRON.** That is the F1/D2 design
working, not a defect — and it is why no spike in this session reported a pass.

---

## BUILD — needed to compile and test

| # | Requirement | Purpose | Verify | Failure mode |
|---|---|---|---|---|
| B1 | **rustc ≥ 1.75, cargo ≥ 1.75** | Workspace crates (§5.1); `seccompiler`/`libseccomp` bindings need ≥ 1.70; edition-2021 workspace. | `rustc --version && cargo --version` | Nothing compiles. On the authoring host: **not installed** [VERIFIED] |
| B2 | **python3 ≥ 3.11, pip ≥ 23** | Workers (§4.6); `tomllib` (3.11+) is used by the reference tooling. | `python3 -V; pip -V` | Workers cannot start. |
| B3 | **protobuf ≥ 4.25 — both sides** | S2 parity: Rust `prost` and Python `protobuf` must produce byte-identical canonical bytes. | `cargo tree -p ultron-proto \| grep prost`; `python3 -c "import google.protobuf as p; print(p.__version__)"` | Parity spike impossible. Authoring host: **`ModuleNotFoundError`** [VERIFIED] |
| B4 | **gcc ≥ 13 or clang ≥ 16** | C shims for `libseccomp`/`libwayland`; `SECCOMP_IOCTL_NOTIF_ADDFD` ioctl wrappers. | `gcc --version \| head -1` / `clang --version \| head -1` | FFI crates fail to build. |
| B5 | **sqlite3 ≥ 3.40** with WAL and loadable extensions | §2.4 schema; `uq_beliefs_one_active` partial index (3.8+); `VACUUM INTO` (3.27+); C8's compaction path. | `sqlite3 --version`; `sqlite3 :memory: "pragma journal_mode=wal; create table t(x); create unique index i on t(x) where x is not null;"` | Migration fails; C8's `VACUUM INTO` unavailable. |
| B6 | **pkg-config, libseccomp-dev, libwayland-dev, libxkbcommon-dev, libinput-dev** | `-sys` crates cannot find headers without these. | `pkg-config --modversion libseccomp libwayland-client xkbcommon libinput` | `cargo build` fails at `*-sys` crates with "could not find system library". |

---

## TEST HOST vs SANDBOX

* **Spikes S0–S3 need the whole RUNTIME group.** S0 in particular needs R3 **and** R4: the
  API must exist *and* the profile must permit installing the filter.
* **A container cannot run S0 unless its seccomp profile allows `seccomp(2)`.** The default
  Docker profile does not. Use `--security-opt seccomp=unconfined` or a custom profile that
  permits `seccomp`/`prctl`.
* **Bare metal or a VM is recommended for Phase 1 gates 12–13.** They assert real `EACCES`
  from the kernel; a permissive-profile container can pass them for the wrong reason (the
  filter was rejected) if the probe in R4 is not run first.
* **If a prerequisite is missing, the gate result is `E_PREREQ_MISSING` — a FAIL, never a
  SKIP.** A skip in a container is indistinguishable from a pass in a summary table, which is
  exactly the failure this document exists to prevent (F1).

### One-command preflight

```bash
# Fails fast, names the first missing capability. Exit 0 == host is eligible.
set -e
abi=$(python3 -c "import ctypes;l=ctypes.CDLL('libc.so.6',use_errno=True);print(l.syscall(444,0,0,1))")
[ "$abi" -ge 4 ] || { echo "E_PREREQ_MISSING landlock-abi: got $abi, need >= 4"; exit 1; }
[ -r /proc/sys/kernel/yama/ptrace_scope ] || { echo "E_PREREQ_MISSING yama-ptrace-scope: absent"; exit 1; }
[ "$(cat /proc/sys/kernel/yama/ptrace_scope)" -le 2 ] || { echo "E_PREREQ_MISSING yama-ptrace-scope: $(cat /proc/sys/kernel/yama/ptrace_scope)"; exit 1; }
grep -q 'SECCOMP_IOCTL_NOTIF_ADDFD' /usr/include/linux/seccomp.h || { echo "E_PREREQ_MISSING seccomp-addfd"; exit 1; }
python3 docs/spikes/probe_seccomp_listener.py || { echo "E_PREREQ_MISSING seccomp-listener"; exit 1; }
[ "$(df --output=avail -m /dev/shm | tail -1)" -gt 32 ] || { echo "E_PREREQ_MISSING shm"; exit 1; }
echo "preflight ok"
```

`probe_seccomp_listener.py` is the ctypes probe already used in `docs/spikes/S0.md`; extract
it into its own file before using the block above verbatim.

---

## Remedy cheatsheet

| Missing | Remedy |
|---|---|
| R1 | Upgrade to kernel ≥ 6.7 (or a distro backport that carries Landlock ABI 4). |
| R2 | `sysctl -w kernel.yama.ptrace_scope=1` (and the bootloader/distro default); kernel `CONFIG_SECURITY_YAMA=y`. |
| R3 | Kernel ≥ 5.10 for `ADDFD`; if the uapi header is old, upgrade `linux-libc-dev`. |
| R4 | `docker --security-opt seccomp=unconfined`, or a custom profile allowing `seccomp`. |
| R5 | A Wayland session with Gamescope; there is no X11 path (§1.5). |
| R6 | Mount a larger `tmpfs` on `/dev/shm`. |
| B1–B6 | `rustup`, distro `-dev` packages, `pip install protobuf>=4.25`. |

---

## Seccomp Constraint (non-negotiable, v1.4.1 §2.5)

Every seccomp decision MUST be either:
  (a) DENY — return an error to the target, OR
  (b) ADDFD — inject a pre-opened file descriptor.

NEVER: inspect a pointer argument and FLAG_CONTINUE the syscall.
The target can rewrite the memory between inspection and execution
(Faraday-class TOCTOU, demonstrated in the literature).

This constraint applies until SECCOMP_IOCTL_NOTIF_PIN_ARGS is
merged upstream (kernel 7.x RFC, unmerged as of 2026-12).

Any patch that reintroduces CONTINUE-with-inspection is a regression
and MUST be rejected at code review, regardless of what it enables.

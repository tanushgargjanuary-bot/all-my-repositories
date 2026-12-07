#!/usr/bin/env bash
# Prerequisite probe for the connect(2) supervisor (task 010b).
#
# §5.6 is explicit that a spike which could not execute its mechanism has FAILED to
# establish it, and that "not run" is indistinguishable from "not needed". So this probe
# exits non-zero with E_PREREQ_MISSING naming the missing capability, and the gates that
# depend on it then report FAIL — never SKIP, never NOT RUN.
#
# Requirements probed:
#   R1  kernel >= 6.7 (Landlock ABI 4: NET_CONNECT_TCP port rules)
#   R2  Yama LSM present (/proc/sys/kernel/yama/ptrace_scope)
#   R4  seccomp(SET_MODE_FILTER, FLAG_NEW_LISTENER) permitted
#   R5  SECCOMP_IOCTL_NOTIF_ADDFD + SECCOMP_ADDFD_FLAG_SEND (Linux >= 5.14)
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

missing=()
notes=()

# ---------------------------------------------------------------- R1: kernel >= 6.7
kernel_release="$(uname -r)"
kernel_major="$(printf '%s' "$kernel_release" | cut -d. -f1)"
kernel_minor="$(printf '%s' "$kernel_release" | cut -d. -f2)"
# Strip a non-numeric suffix (6.7.0-rc1 -> 0) before comparing.
kernel_minor="${kernel_minor%%[!0-9]*}"
if [[ -z "$kernel_major" || -z "$kernel_minor" ]]; then
    missing+=("R1:kernel-version-unparseable:$kernel_release")
elif (( kernel_major < 6 || (kernel_major == 6 && kernel_minor < 7) )); then
    missing+=("R1:kernel-too-old:$kernel_release (< 6.7)")
else
    notes+=("R1 ok: kernel $kernel_release")
fi

# Landlock ABI, if the syscall is available at all. `landlock_create_ruleset(NULL, 0,
# LANDLOCK_CREATE_RULESET_VERSION)` returns the ABI as a positive number.
if command -v python3 >/dev/null 2>&1; then
    abi="$(python3 - <<'PY' 2>/dev/null || echo "unknown"
import ctypes, errno
libc = ctypes.CDLL("libc.so.6", use_errno=True)
LANDLOCK_CREATE_RULESET_VERSION = 1
# syscall numbers: x86-64 444, aarch64 444
import platform
nr = 444
res = libc.syscall(nr, 0, 0, LANDLOCK_CREATE_RULESET_VERSION)
if res < 0:
    e = ctypes.get_errno()
    if e == errno.ENOSYS:
        print("absent")
    else:
        print(f"error:{e}")
else:
    print(res)
PY
)"
    if [[ "$abi" == "absent" ]]; then
        missing+=("R1:landlock-absent")
    elif [[ "$abi" == error:* ]]; then
        missing+=("R1:landlock-probe-failed:${abi#error:}")
    elif [[ "$abi" =~ ^[0-9]+$ ]] && (( abi < 4 )); then
        missing+=("R1:landlock-abi-too-old:$abi (< 4, Linux 6.7)")
    else
        notes+=("R1 ok: Landlock ABI $abi")
    fi
fi

# ---------------------------------------------------------------- R2: Yama present
if [[ -r /proc/sys/kernel/yama/ptrace_scope ]]; then
    notes+=("R2 ok: Yama ptrace_scope=$(cat /proc/sys/kernel/yama/ptrace_scope)")
else
    missing+=("R2:yama-absent")
fi

# ------------------------------------------------------- R4/R5: seccomp listener + ADDFD
# A tiny C probe, compiled on the spot, is the only honest test: shell cannot call
# seccomp(2) with FLAG_NEW_LISTENER, and the answer depends on the container's
# capabilities rather than on kernel version alone.
probe_dir="$(mktemp -d)"
trap 'rm -rf "$probe_dir"' EXIT
probe_src="$probe_dir/probe.c"
probe_bin="$probe_dir/probe"

cat > "$probe_src" <<'C'
#include <errno.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(void) {
    struct sock_filter filter[] = {
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
    };
    struct sock_fprog prog = {
        .len = (unsigned short)(sizeof(filter) / sizeof(filter[0])),
        .filter = filter,
    };

    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == -1) {
        printf("R4 nnpr:%d\n", errno);
        return 2;
    }

    long fd = syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER,
                      SECCOMP_FILTER_FLAG_NEW_LISTENER, &prog);
    if (fd < 0) {
        printf("R4 listener:%d\n", errno);
        return 2;
    }
    close((int)fd);

    /* ADDFD is a compile-time capability: if these macros are absent the headers are
       older than Linux 5.14 and the mechanism cannot be expressed at all. */
#ifdef SECCOMP_IOCTL_NOTIF_ADDFD
    printf("R5 addfd:ok\n");
#else
    printf("R5 addfd:missing-macro\n");
    return 2;
#endif
#ifdef SECCOMP_ADDFD_FLAG_SEND
    printf("R5 send:ok\n");
#else
    printf("R5 send:missing-macro\n");
    return 2;
#endif

    printf("R4 ok: listener installed\n");
    return 0;
}
C

if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1 && ! command -v clang >/dev/null 2>&1; then
    missing+=("R4:no-c-compiler-to-probe")
else
    compiler="$(command -v cc || command -v gcc || command -v clang)"
    if ! "$compiler" -O0 -o "$probe_bin" "$probe_src" 2>"$probe_dir/cc.log"; then
        missing+=("R4:probe-compile-failed:$(tr '\n' ' ' < "$probe_dir/cc.log" | head -c 200)")
    else
        probe_output="$("$probe_bin" 2>&1)"
        probe_status=$?
        # Order matters: the success forms end in ":ok", so they must be matched before
        # the failure prefixes. Getting this backwards reported "R5 addfd:ok" as a
        # missing capability.
        while IFS= read -r line; do
            [[ -z "$line" ]] && continue
            case "$line" in
                *":ok" | *"ok: "*)
                    notes+=("$line") ;;
                "R4 listener:"*)
                    # EACCES(13)/EPERM(1) most often; the errno says which.
                    missing+=("R4:seccomp-listener-denied:errno=${line#R4 listener:}") ;;
                "R4 nnpr:"*)
                    missing+=("R4:no-new-privs-denied:errno=${line#R4 nnpr:}") ;;
                "R5 addfd:"*)
                    missing+=("R5:addfd-unavailable:${line#R5 addfd:}") ;;
                "R5 send:"*)
                    missing+=("R5:addfd-send-unavailable:${line#R5 send:}") ;;
                *)
                    notes+=("unclassified:$line") ;;
            esac
        done <<< "$probe_output"
        if (( probe_status == 0 )) && (( ${#missing[@]} == 0 )); then
            notes+=("R4/R5 ok: seccomp listener + ADDFD + FLAG_SEND available")
        fi
    fi
fi

# ---------------------------------------------------------------- verdict
for note in "${notes[@]}"; do
    printf 'prereq: %s\n' "$note"
done

if (( ${#missing[@]} > 0 )); then
    printf 'E_PREREQ_MISSING: the connect(2) supervisor cannot be established.\n' >&2
    for item in "${missing[@]}"; do
        printf 'E_PREREQ_MISSING: %s\n' "$item" >&2
    done
    cat >&2 <<'MSG'
E_PREREQ_MISSING: gates 12 and 13 will report FAIL, not SKIP. A mechanism that could
E_PREREQ_MISSING: not be installed has not been established (§5.6).
E_PREREQ_MISSING: The permitted degradation is network-namespace-only WITH the per-port
E_PREREQ_MISSING: rule dropped and `CAPABILITY_DOWNGRADE per_port_rules=false` logged at
E_PREREQ_MISSING: startup. A racy FLAG_CONTINUE path is not a fallback.
MSG
    exit 1
fi

printf 'prereq: all prerequisites satisfied\n'
exit 0

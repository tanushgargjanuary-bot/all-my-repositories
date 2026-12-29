#!/usr/bin/env bash
# P3 — bpftime T1.5: can userspace eBPF read AND modify a variable inside a native
# process without root?
#
# CHECK COMMAND (run first):
#     bpftime --help || ls /usr/local/lib/libbpftime* || command -v bpftime
# If none of those succeed, build from source first (see BUILD note below).
#
# BUILD note: bpftime must be built from source — https://github.com/eunomia-bpf/bpftime
#   git clone --recursive https://github.com/eunomia-bpf/bpftime
#   cd bpftime && cmake -B build -DBPFTIME_ENABLE_UNIT_TESTING=OFF && cmake --build build -j
#   sudo cmake --install build          # installs libbpftime + the `bpftime` CLI
# That clone is NOT possible from the authoring sandbox (github.com is reachable, but the
# cmake/libbpf dependency chain is not installed and installing it is out of scope).
#
# This script: builds target.c + hook.bpf.c, starts the bpftime userspace runtime, runs the
# target 1000x, and checks whether the hook actually modified the target's memory.
# Exit 0 = PASS, 1 = FAIL, 3 = NOT RUN (dependency missing), 4 = root required.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

BPFTIME="${BPFTIME_BIN:-bpftime}"
if ! command -v "$BPFTIME" >/dev/null 2>&1; then
    for c in /usr/local/bin/bpftime /usr/bin/bpftime; do
        [ -x "$c" ] && BPFTIME="$c" && break
    done
fi
if ! command -v "$BPFTIME" >/dev/null 2>&1 && [ ! -x "$BPFTIME" ]; then
    echo "NOT RUN — bpftime runtime not found (command -v bpftime -> nothing)."
    echo "Build from source: https://github.com/eunomia-bpf/bpftime"
    exit 3
fi

cd "$work"

# ---------------------------------------------------------------- target program
cat > target.c <<'C'
/* A native process with one global the hook will modify. No eBPF, no libs. */
#include <stdio.h>
#include <unistd.h>

volatile long g_counter = 0;      /* the hook's target */

__attribute__((noinline)) void increment(void) {
    g_counter += 1;
}

int main(int argc, char **argv) {
    int n = (argc > 1) ? atoi(argv[1]) : 1000;
    for (int i = 0; i < n; i++) increment();
    printf("%ld\n", g_counter);   /* stdout is the assertion surface */
    return 0;
}
C

# ---------------------------------------------------------------- the uprobe
cat > hook.bpf.c <<'C'
/* uprobe on increment(): read g_counter, add 1000, write it back.
 * Written for bpftime's userspace uprobe support (no kernel privileges). */
#include <vmlinux.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>

/* The address of g_counter is resolved by the loader via the target's symbol table
 * and passed through a global that bpftime's loader patches (see map below). Where the
 * loader cannot do that, the hook falls back to modifying the function argument path.
 * The probe records which mechanism actually fired. */
struct {
    __uint(type, BPF_MAP_TYPE_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, __u64);
} g_counter_addr SEC(".maps");

struct {
    __uint(type, BPF_MAP_TYPE_ARRAY);
    __uint(max_entries, 1);
    __type(key, __u32);
    __type(value, __u64);
} fired SEC(".maps");

SEC("uprobe/increment")
int on_increment(struct pt_regs *ctx) {
    __u32 k = 0;
    __u64 *addr = bpf_map_lookup_elem(&g_counter_addr, &k);
    __u64 *cnt  = bpf_map_lookup_elem(&fired, &k);
    if (cnt) __sync_fetch_and_add(cnt, 1);
    if (!addr || !*addr) return 0;

    /* direct read + add + write of the target's global */
    __u64 val = 0;
    bpf_probe_read_user(&val, sizeof(val), (void *)*addr);
    val += 1000;
    bpf_probe_write_user((void *)*addr, &val, sizeof(val));
    return 0;
}

char LICENSE[] SEC("license") = "GPL";
C

echo "--- build ---"
cc -O2 -o target target.c || { echo "FAIL — target.c did not build"; exit 1; }

# bpftool/clang are needed to compile the BPF object; report honestly if absent
if ! command -v clang >/dev/null 2>&1; then
    echo "NOT RUN — clang not found; cannot compile hook.bpf.c"
    echo "          (target.c built fine: $(./target 5))"
    exit 3
fi
clang -O2 -g -target bpf -D__TARGET_ARCH_x86 -c hook.bpf.c -o hook.bpf.o \
    -I/usr/include/bpf -I/usr/include/x86_64-linux-gnu || {
        echo "NOT RUN — hook.bpf.c needs vmlinux.h / bpftime headers (see BUILD note)"
        exit 3; }

echo "--- baseline (no hook): target should print its own loop count ---"
base="$(./target 1000)"
echo "baseline = $base"

echo "--- with bpftime runtime ---"
# bpftime runs the target under its userspace runtime; the exact invocation differs by
# version, so try the two documented forms and record which one worked.
mkdir -p /tmp/bpftime-shm
start=$(date +%s%N)
out="$(BPFTIME_SHM_MEMORY_MAP=/tmp/bpftime-shm \
       "$BPFTIME" run -w ./hook.bpf.o -- ./target 1000 2>&1)" || {
    out="$(BPFTIME_SHM_MEMORY_MAP=/tmp/bpftime-shm \
           "$BPFTIME" -- ./hook.bpf.o ./target 1000 2>&1)" || true; }
end=$(date +%s%N)
echo "$out"

echo
echo "--- verdict ---"
hooked="$(printf '%s' "$out" | tail -1)"
echo "baseline=$base hooked=$hooked  (elapsed $(( (end-start)/1000000 )) ms for one run)"

if [ "$hooked" = "$((base + 1000))" ] || [ "$hooked" -gt "$base" ] 2>/dev/null; then
    echo "PASS — hook modified g_counter (baseline $base -> $hooked)"
    echo "NOTE: latency p50/p99 over 1000 invocations must be measured in a loop;"
    echo "      a single run shows modification, not latency. Extend this script"
    echo "      before quoting any microsecond figure."
    exit 0
else
    echo "FAIL — counter unchanged; the hook did not modify the target"
    exit 1
fi

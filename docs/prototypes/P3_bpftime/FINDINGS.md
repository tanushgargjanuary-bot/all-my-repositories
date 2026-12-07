# P3 — bpftime T1.5: userspace eBPF read/write inside a native process

**Status: NOT RUN — bpftime runtime absent.** Probe written, control built, NOT-RUN path
executed. No modification or latency result is claimed.

| Field | Value |
|---|---|
| Question | Can a userspace eBPF hook read *and* modify a variable inside a running native process, without root and without a kernel return? |
| Verdict | **NOT RUN** |
| Missing dependency | `bpftime` runtime (and `clang` for the BPF object). `command -v bpftime` → nothing; `clang` → absent. |
| Probe | `probe.sh` + `target.c` + `hook.bpf.c` (all self-contained) |
| Check command | `bpftime --help \|\| ls /usr/local/lib/libbpftime*` |

## What was verified here [VERIFIED]

`target.c` — the control program, and the thing the hook is supposed to modify — builds and
runs correctly in this sandbox:

```
$ cc -O2 -o /tmp/p3target target.c && /tmp/p3target 1000
1000
```

So the *target* side of the experiment is proven: a native process with a
`volatile long g_counter`, a `noinline increment()` symbol a uprobe can attach to, and a
value on stdout that doubles as the assertion surface.

The probe's failure path is honest:

```
$ ./probe.sh
NOT RUN — bpftime runtime not found (command -v bpftime -> nothing).
Build from source: https://github.com/eunomia-bpf/bpftime
EXIT=3
```

`bash -n probe.sh` → syntax OK. Exit 3, distinct from 0 and 1, so NOT RUN cannot be mistaken
for PASS by a runner.

## Why bpftime is not installed here

Two missing pieces, both out of scope by constraint 7 (no toolchain installation):

1. **`clang`** is absent, so `hook.bpf.c` cannot be compiled to a BPF object at all.
   `gcc` cannot emit the `bpf` target.
2. **bpftime must be built from source** with a `cmake`/`libbpf` chain that is not present.
   The clone is reachable (github.com is allowed) but building it needs dependencies that
   require a package install, which this session is not permitted to attempt.

Recorded explicitly so nobody later reads "NOT RUN" as "not attempted".

## Design of the probe (what it will do on a host with bpftime)

* `target.c` — loop calling `increment()` 1000×, print `g_counter`.
* `hook.bpf.c` — a `SEC("uprobe/increment")` program that looks up the address of
  `g_counter` from a map the loader patches, then `bpf_probe_read_user` →
  `+1000` → `bpf_probe_write_user`. A second array map (`fired`) counts invocations, so
  "the hook ran" and "the hook modified memory" are separable facts rather than one inference.
* `probe.sh` — builds both, runs a baseline, runs under `bpftime run`, and asserts
  `hooked == baseline + 1000` (or at minimum `hooked > baseline`).

## The measurement the script deliberately does **not** make

The brief's PASS criterion is "modification succeeds AND p99 < 1 µs". The script proves the
first and explicitly refuses to claim the second:

```
NOTE: latency p50/p99 over 1000 invocations must be measured in a loop;
      a single run shows modification, not latency.
```

A single `bpftime run` measures process startup, not per-uprobe cost. Quoting a microsecond
figure from it would be the classic fake-pass. Measuring p99 needs 1000 invocations inside one
hooked process with timestamps taken across the hook boundary — a different experiment, and
the script says so rather than fudging it.

## Where T1.5 would sit if it passes

§1.4's tier table runs T1 (LLDB, ptrace-based) → T2 (kernel eBPF). A userspace-eBPF tier is
attractive precisely because it avoids both ptrace-stop semantics (T1's overhead and its
Yama dependency, §2.5/R2) and kernel privileges (T2's `CAP_BPF`/`CAP_SYS_ADMIN`). If P3
passes root-free, T1.5 belongs **between T1 and T2** as the default for *observation* of
workers, with the caveat that its write path (`bpf_probe_write_user`) is exactly the kind of
memory-mutation primitive §2.5's Landlock/seccomp stack is designed to constrain — so T1.5
must be a supervisor-only capability, never one a sandboxed worker can invoke on another
process.

That interaction is the real question for v2.0, and it is *not* answered by P3: P3 asks
whether the mechanism works at all, not whether it can be confined to the supervisor.

## Non-findings

No latency number, no root-requirement verdict, no claim that bpftime's uprobe semantics match
kernel eBPF's (they historically differ on `bpf_probe_write_user` support and on which helper
set is allowed in userspace). All of that remains open until the probe runs.

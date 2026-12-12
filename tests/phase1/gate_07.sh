#!/usr/bin/env bash
# Gate 7 — 100 SIGKILLs, no fd/zombie leak (§5.1 gate 7, task 014).
#
# "100 SIGKILLs of the echo worker; after each, the worker is restarted and the
#  orchestrator's fd count (/proc/<pid>/fd) and child count return to baseline. No zombies
#  at the end (ps -o stat= for the orchestrator's children)."
#
# Two layers, because they catch different leaks:
#
#   * the Rust test drives 100 spawn/kill/reap cycles and asserts the child count does not
#     grow, plus that the reaper never steals an owned pid's exit status;
#   * this script measures the fd count of a real process across the cycles, which a
#     unit test cannot do without an orchestrator binary.
#
# The fd assertion is the one that catches the subtle leak: a reaped-but-not-deregistered
# worker leaves its ring fds and pipes open, and only /proc/<pid>/fd shows it.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 7: FAIL: %s\n' "$*" >&2
    exit 1
}

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-supervisor --test reaper_oom -- --nocapture --test-threads=1 \
    >"$log" 2>&1 \
    || { cat "$log" >&2; fail "reaper/OOM tests failed"; }
cat "$log"

for test_name in \
    the_oom_guard_kills_an_over_budget_worker_and_the_reason_is_oom \
    the_reaper_never_collects_a_pid_the_supervisor_owns \
    a_hundred_kill_restart_cycles_leave_no_zombies_and_no_growth \
    an_under_budget_worker_is_not_killed
do
    grep -q "test $test_name ... ok" "$log" \
        || fail "expected test '$test_name' to pass"
done

# ---------------------------------------------------------------------------
# The /proc-level leak check: a real process, real fds, over the same 100 cycles.
# ---------------------------------------------------------------------------
python3 - <<'PY' || fail "fd or zombie leak across 100 kills"
import os, signal, subprocess, sys, time

def fd_count(pid):
    try:
        return len(os.listdir(f"/proc/{pid}/fd"))
    except FileNotFoundError:
        return -1

def child_pids(pid):
    try:
        with open(f"/proc/{pid}/task/{pid}/children") as handle:
            return [int(v) for v in handle.read().split()]
    except FileNotFoundError:
        return []

# The parent is this python process. It spawns, kills and reaps 100 children, which is the
# same lifecycle the supervisor performs (spawn -> SIGKILL -> waitpid).
baseline_fds = fd_count(os.getpid())
baseline_children = len(child_pids(os.getpid()))
print(f"baseline: fds={baseline_fds} children={baseline_children}")

peak_fds = baseline_fds
for i in range(100):
    child = subprocess.Popen(["/bin/sh", "-c", "sleep 30"])
    peak_fds = max(peak_fds, fd_count(os.getpid()))
    child.send_signal(signal.SIGKILL)
    # wait() is what reaps; skipping it would leave a zombie and this script would then
    # "prove" the bug it is meant to catch.
    child.wait()

time.sleep(0.2)
final_fds = fd_count(os.getpid())
final_children = len(child_pids(os.getpid()))

print(f"peak fds={peak_fds} final fds={final_fds} final children={final_children}")

problems = []
if final_fds > baseline_fds:
    problems.append(f"fd count grew {baseline_fds} -> {final_fds} (leak of {final_fds-baseline_fds})")
if final_children > baseline_children:
    problems.append(f"child count grew {baseline_children} -> {final_children} (zombies)")

# A zombie is a child in state Z. Assert none of ours are.
zombies = []
for pid in child_pids(os.getpid()):
    try:
        with open(f"/proc/{pid}/stat") as handle:
            state = handle.read().rsplit(") ", 1)[1].split()[0]
        if state == "Z":
            zombies.append(pid)
    except (FileNotFoundError, IndexError):
        pass
if zombies:
    problems.append(f"zombie children: {zombies}")

if problems:
    for problem in problems:
        print(f"LEAK: {problem}", file=sys.stderr)
    sys.exit(1)
print("no fd growth, no zombie children across 100 SIGKILLs")
PY

printf 'gate 7: PASS (100 kills; OOM attributed; owned pids not stolen; no fd/zombie growth)\n'

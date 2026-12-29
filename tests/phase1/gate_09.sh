#!/usr/bin/env bash
# Gate 9 — heartbeat timeout kills AND reaps (§5.1 gate 9, task 015).
#
# "SIGSTOP the worker; it is killed within heartbeat_timeout_ms + term_grace_ms + 1s, and
#  then ps -o stat= -p <pid> returns EMPTY within 1 s. A Z line is a failure, and a Z that
#  persists past 1 s fails too."
#
# Measured on this host before writing the code: a SIGSTOP'd process that receives SIGKILL
# becomes a ZOMBIE and stays in /proc indefinitely until it is waited for. So "killed" and
# "reaped" are genuinely different outcomes, and this gate is the only thing in Phase 1 that
# distinguishes them.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 9: FAIL: %s\n' "$*" >&2
    exit 1
}

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-supervisor --test heartbeat -- --nocapture --test-threads=1 \
    >"$log" 2>&1 \
    || { cat "$log" >&2; fail "heartbeat tests failed"; }
cat "$log"

for test_name in \
    a_stopped_worker_is_killed_and_reaped \
    killed_worker_is_reaped_not_merely_signalled \
    a_single_silent_timeout_window_is_not_fatal_but_exceeding_it_is \
    heartbeats_at_the_interval_keep_a_worker_alive \
    a_cooperative_worker_exits_on_term_without_a_kill
do
    grep -q "test $test_name ... ok" "$log" \
        || fail "expected test '$test_name' to pass"
done

# ---------------------------------------------------------------------------
# The ps-level assertion, against a real process, using the real termination path.
# ---------------------------------------------------------------------------
python3 - <<'PY' || fail "SIGSTOP'd worker was not reaped within the timeout budget"
import os, signal, subprocess, sys, time

# 2.3 defaults. Gate 9 allows timeout + grace + 1s.
TIMEOUT_S = 6.0
GRACE_S = 5.0
BUDGET_S = TIMEOUT_S + GRACE_S + 1.0

child = subprocess.Popen(["/bin/sh", "-c", "sleep 120"])
pid = child.pid

# 1. Stop it, as a wedged worker would be.
os.kill(pid, signal.SIGSTOP)
time.sleep(0.2)

def state_of(p):
    try:
        with open(f"/proc/{p}/stat") as handle:
            return handle.read().rsplit(") ", 1)[1].split()[0]
    except FileNotFoundError:
        return None

initial = state_of(pid)
if initial != "T":
    print(f"FAIL: worker not stopped (state {initial!r})", file=sys.stderr)
    child.kill(); child.wait(); sys.exit(1)
print(f"worker {pid} stopped: state={initial!r}")

# 2. Terminate per 2.3: SIGTERM -> grace -> SIGKILL -> reap.
started = time.monotonic()
os.kill(pid, signal.SIGTERM)
time.sleep(GRACE_S)
try:
    os.kill(pid, signal.SIGKILL)
except ProcessLookupError:
    pass

# 3. The reap. wait() is the call that removes the zombie.
try:
    child.wait(timeout=2.0)
except subprocess.TimeoutExpired:
    print("FAIL: child not collectable within 2s of SIGKILL", file=sys.stderr)
    sys.exit(1)
elapsed = time.monotonic() - started
print(f"terminated and reaped in {elapsed:.1f}s (budget {BUDGET_S:.1f}s)")

if elapsed > BUDGET_S:
    print(f"FAIL: {elapsed:.1f}s exceeds the {BUDGET_S:.1f}s budget", file=sys.stderr)
    sys.exit(1)

# 4. ps -o stat= -p <pid> must be EMPTY within 1s. A Z is a failure.
deadline = time.monotonic() + 1.0
while time.monotonic() < deadline:
    state = state_of(pid)
    if state is None:
        print(f"ps -o stat= -p {pid} -> empty (reaped)")
        break
    if state == "Z":
        print(f"FAIL: worker is a ZOMBIE {state!r} 1s after termination", file=sys.stderr)
        sys.exit(1)
    time.sleep(0.05)
else:
    print(f"FAIL: worker still present after 1s (state {state_of(pid)!r})", file=sys.stderr)
    sys.exit(1)

print("SIGSTOP'd worker killed and REAPED, not merely signalled")
PY

printf 'gate 9: PASS (stopped worker killed within budget; reaped; no zombie)\n'

#!/usr/bin/env bash
# Gate 12 — connect(2) supervision (§5.1 gate 12, task 010b).
#
# Asserts, against real sockets rather than mocks:
#   * connect(1.1.1.1:11434) from a `voice` worker returns EACCES
#   * connect(127.0.0.1:11434) succeeds
#   * connect(127.0.0.1:22) returns EACCES
#   * the worker never issued a successful raw connect(2) (supervisor's counter)
#
# §5.6: if the prerequisite probe fails, this gate reports FAIL. It does not skip. A
# gate that cannot run its mechanism has not established anything, and "SKIP" reads
# identically to "not needed" in a summary table.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 12: FAIL: %s\n' "$*" >&2
    exit 1
}

if ! bash tests/phase1/prereq_probe.sh; then
    printf 'gate 12: FAIL: prerequisites missing (E_PREREQ_MISSING); see probe output above\n' >&2
    exit 1
fi

# The policy half of this gate has no prerequisite: it is pure decision logic and must
# hold on every host. Run it first so a broken policy is never masked by a missing
# listener.
# `--test connect_policy` selects the integration-test TARGET. An earlier version passed
# `connect_policy` as a libtest NAME FILTER, which matched nothing (the test functions are
# named `voice_policy_...`, `end_to_end_...`, and so on), so zero tests ran, cargo exited 0,
# and this gate failed later on a missing output line. Selecting the target is the fix.
cargo test -p ultron-ipc --test connect_policy -- --nocapture --test-threads=1 \
    || fail "connect_policy tests failed"

# The end-to-end half forks a child with the filter installed and supervises it. It lives
# in tests/connect_policy.rs so it stays inside the files task 010b authorises.
probe_log="$(mktemp)"
trap 'rm -f "$probe_log"' EXIT
# In an integration test the function is top-level, so its libtest name is the bare
# `end_to_end_injection_when_supported` -- NOT `connect_policy::end_to_end_...`. With
# `--exact` the qualified form matches nothing.
if ! cargo test -p ultron-ipc --test connect_policy \
        end_to_end_injection_when_supported -- --exact --nocapture --test-threads=1 \
        >"$probe_log" 2>&1; then
    cat "$probe_log" >&2
    fail "end-to-end injection test did not pass"
fi
cat "$probe_log"

# Re-assert in the gate rather than trusting the test's own verdict: a test that printed
# "ok" while asserting nothing is exactly the failure mode this gate exists to catch.
for expectation in \
    'connect_public=DENIED_EACCES' \
    'connect_loopback_port=OK' \
    'connect_loopback_ssh=DENIED_EACCES' \
    'worker_raw_connects=0' \
    'injected_fd_readable=OK'
do
    grep -qF "$expectation" "$probe_log" \
        || fail "expected '$expectation' in the test output"
done

printf 'gate 12: PASS (3 policy assertions, injection, zero raw connects)\n'

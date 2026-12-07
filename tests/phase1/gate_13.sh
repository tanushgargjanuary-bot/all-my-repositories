#!/usr/bin/env bash
# Gate 13 — no UDP (§5.1 gate 13, task 010b).
#
# `socket(AF_INET, SOCK_DGRAM, 0)` in the `memory` worker must return EACCES. Landlock
# at ABI 4 constrains TCP connect only -- it has no UDP rule at all -- so this is the one
# network capability that must be shut by seccomp or not at all.
#
# Also asserts SOCK_RAW, which is the same hole wearing a different hat: an
# unprivileged process cannot normally create one, but "cannot normally" is not a policy
# and the filter costs one instruction.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 13: FAIL: %s\n' "$*" >&2
    exit 1
}

if ! bash tests/phase1/prereq_probe.sh; then
    printf 'gate 13: FAIL: prerequisites missing (E_PREREQ_MISSING); see probe output above\n' >&2
    exit 1
fi

probe_log="$(mktemp)"
trap 'rm -f "$probe_log"' EXIT
# Bare test name: integration-test functions have no module path in their libtest name.
if ! cargo test -p ultron-ipc --test connect_policy \
        deny_all_filter_refuses_udp_and_raw_sockets -- --exact --nocapture --test-threads=1 \
        >"$probe_log" 2>&1; then
    cat "$probe_log" >&2
    fail "UDP denial test did not pass"
fi
cat "$probe_log"

for expectation in \
    'memory_udp_socket=DENIED_EACCES' \
    'memory_raw_socket=DENIED_EACCES' \
    'memory_tcp_socket=OK'
do
    grep -qF "$expectation" "$probe_log" \
        || fail "expected '$expectation' in the test output"
done

printf 'gate 13: PASS (UDP and raw sockets denied, TCP socket still creatable)\n'

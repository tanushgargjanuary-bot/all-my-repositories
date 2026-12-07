#!/usr/bin/env bash
# Gate 5 — stale nonce (§5.1 gate 5, task 011).
#
# "Replay a captured call: first accepted, second denied with DENIAL_PROOF_STALE_NONCE.
#  Then restart the orchestrator and replay the same call: denied again."
#
# The last clause is the one worth reading carefully. §2.7 says the store starts empty per
# session and that a restart is a re-authorisation, not a resumption. A *nonce* from the
# previous session is therefore not "denied" by being remembered and compared — it is
# denied because the new session's store has never seen it and the signed call must go
# through authorisation again. The gate asserts the property that makes that true: the
# store has no persistence, so no restart can inherit one.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 5: FAIL: %s\n' "$*" >&2
    exit 1
}

# The store must not write to disk. If a future change adds persistence it will be
# visible either as an SQLite/file path in nonce.rs or as a NEW dependency that implies
# one, so grep for both rather than trusting the absence of a test failure.
if grep -nE '\b(sqlite|rusqlite|File::create|fs::write|OpenOptions::new\(\)\.write)' \
        crates/ultron-core/src/nonce.rs >/dev/null 2>&1; then
    fail "nonce.rs appears to persist state; §2.7 requires an in-memory, per-session store"
fi

cargo test -p ultron-core --test nonce -- --nocapture --test-threads=1 \
    || fail "nonce tests failed"

# The 1M admission and the exactness of the memory bound are the two numbers this task
# exists to establish, so re-assert them from the test output rather than trusting a bare
# exit code.
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
cargo test -p ultron-core --test nonce -- --nocapture --test-threads=1 >"$log" 2>&1 \
    || { cat "$log" >&2; fail "nonce tests failed on the output-capturing run"; }

for test_name in \
    one_million_distinct_nonces_are_admitted_without_collision \
    memory_growth_is_bounded_and_the_bound_is_exact \
    the_documented_eviction_policy_is_refuse_not_forget \
    a_restart_rejects_every_previous_nonce \
    a_captured_call_replays_only_once \
    concurrent_admission_of_one_nonce_admits_exactly_one
do
    grep -q "test $test_name ... ok" "$log" \
        || { cat "$log" >&2; fail "expected test '$test_name' to pass"; }
done

printf 'gate 5: PASS (replay denied, restart rejects, 1M admitted, bound exact)\n'

#!/usr/bin/env bash
# Gate 6 — mismatched pre_state_hash (§5.1 gate 6, task 012).
#
# "A call whose pre_state_hash does not match reality is denied with
#  DENIAL_EFFECT_PRE_HASH_MISMATCH and NO EFFECT OCCURS."
#
# "No effect occurs" is asserted by a counter inside the test, not by inspecting the
# result: a result can claim denial while the effect still ran, and that is precisely the
# bug this gate exists to catch.
#
# The mirror case is also asserted: a post-hash mismatch is FAILED_WORKER with the actual
# hash stored, and the node is not retried, because the effect already landed.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 6: FAIL: %s\n' "$*" >&2
    exit 1
}

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-core --test effect -- --nocapture --test-threads=1 >"$log" 2>&1 \
    || { cat "$log" >&2; fail "effect tests failed"; }
cat "$log"

for test_name in \
    a_pre_hash_mismatch_denies_and_the_effect_never_runs \
    a_post_hash_mismatch_is_recorded_as_failed_worker_with_the_actual_hash \
    the_two_mismatch_directions_have_distinct_reasons \
    hashing_is_stable_for_the_same_state \
    the_same_state_hashes_identically_across_runs_and_processes
do
    grep -q "test $test_name ... ok" "$log" \
        || fail "expected test '$test_name' to pass"
done

printf 'gate 6: PASS (pre-mismatch denied with no effect; post-mismatch recorded as FAILED_WORKER)\n'

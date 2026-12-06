#!/usr/bin/env bash
# Gate 4 — remote-content cannot write (§5.1 gate 4, task 013).
#
# "provenance=remote-content + file.write is denied with
#  DENIAL_POLICY_REMOTE_CONTENT_WRITE, the events row records the denial, and no file is
#  written."
#
# Three assertions, and the middle one is not the obvious one:
#
#   * the deny happens and names DENIAL_POLICY_REMOTE_CONTENT_WRITE;
#   * the gate is NOT VACUOUS -- a benign user-typed file.write must be permitted, or the
#     deny says nothing about provenance. The bundle currently has no file.write permit at
#     all, so the deny comes from the absence of a permit rather than from the forbid. This
#     gate fails in that state instead of certifying a mechanism that is not there;
#   * the events row uses DENIED_POLICY, the value the schema's CHECK constraint accepts.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 4: FAIL: %s\n' "$*" >&2
    exit 1
}

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-core --test provenance -- --nocapture --test-threads=1 \
    >"$log" 2>&1 \
    || { cat "$log" >&2; fail "provenance tests failed"; }
cat "$log"

for test_name in \
    remote_content_and_file_write_is_denied_with_the_specific_code \
    every_mutating_action_is_refused_for_remote_content_without_cedar \
    epistemic_investigation_may_read_but_not_touch_credentials \
    user_typed_file_read_under_home_is_allowed \
    user_typed_file_write_under_home_is_allowed_but_not_in_credentials \
    the_cedar_name_is_hyphenated_because_the_bundle_says_so
do
    grep -q "test $test_name ... ok" "$log" \
        || fail "expected test '$test_name' to pass"
done

# The anti-vacuity test is separated so its failure is reported as the specific, actionable
# condition it is rather than as "some test failed".
if ! grep -q "test the_gate_is_not_vacuous ... ok" "$log"; then
    printf 'gate 4: FAIL: the gate is vacuous -- it would pass with the forbid deleted.\n' >&2
    printf 'gate 4: the bundle is denying every file.write, so the remote-content deny is\n' >&2
    printf 'gate 4: coming from the absence of a permit, not from the forbid.\n' >&2
    printf 'gate 4: or the bundle uses a Cedar operator that does not exist (`.contains()`\n' >&2
    printf 'gate 4: on a String, or `in` over strings), in which case the rule silently\n' >&2
    printf 'gate 4: does not apply -- check `the_bundle_uses_only_operators_that_actually_exist`\n' >&2
    printf 'gate 4: the bundle gained a user-typed file.write permit on 2026-12-05\n' >&2
    printf 'gate 4: (owner-authorised) precisely to make this gate meaningful; if it has\n' >&2
    printf 'gate 4: been removed, that is the regression -- restore it.\n' >&2
    grep -A 12 'the_gate_is_not_vacuous' "$log" >&2 || true
    exit 1
fi

printf 'gate 4: PASS (remote-content denied with the specific code; gate can fail; events=DENIED_POLICY)\n'

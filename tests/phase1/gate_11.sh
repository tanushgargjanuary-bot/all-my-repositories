#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

test_name="sandbox::landlock::tests::landlock_abi_3_rejects_network_worker_before_spawn"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-supervisor --lib "$test_name" -- --exact --nocapture \
    >"$log" 2>&1 || { cat "$log" >&2; exit 1; }
cat "$log"

grep -qF "test $test_name ... ok" "$log" || {
    printf 'gate 11: FAIL: expected Landlock ABI refusal test did not run successfully\n' >&2
    exit 1
}
printf 'gate 11: PASS (network worker is refused below Landlock ABI 4)\n'

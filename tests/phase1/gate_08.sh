#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

cargo test -p ultron-supervisor --test landlock \
    landlock_worker_confines_filesystem_writes -- --exact --nocapture \
    >"$log" 2>&1 || { cat "$log" >&2; exit 1; }
cat "$log"

grep -qF 'test landlock_worker_confines_filesystem_writes ... ok' "$log" || {
    printf 'gate 8: FAIL: expected Landlock confinement test did not run successfully\n' >&2
    exit 1
}
printf 'gate 8: PASS (filesystem writes outside the allowlist are denied)\n'

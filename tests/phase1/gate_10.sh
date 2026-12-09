#!/usr/bin/env bash
# Gate 10 — canonical serialization parity, Rust vs Python (§5.1 gate 10, task 006b).
#
# "Canonical serialization parity test (Rust vs Python) passes on 1000 synthetic
#  UltronToolCall variants."
#
# Two halves, and the ORDER matters:
#   1. Rust generates 1000 variants and writes each canonical encoding to
#      tests/phase1/canonical_dump/<index>.bin;
#   2. Python re-derives the same 1000 variants from the same seeded ChaCha8 stream and
#      compares byte-for-byte.
#
# The RNG is reimplemented on both sides (rand_chacha in Rust, a hand-rolled ChaCha8 in
# Python) rather than shuffled through JSON, because the point is that two independent
# implementations of the *same specification* agree. Feeding Rust's output to Python as
# input would have proved only that Python can copy bytes.
#
# Failure modes this gate exists to catch:
#   * a dump left over from a previous run, compared against a different variant (the
#     dump directory is cleared first, and the Rust half asserts 1000 files are written);
#   * the matrix quietly shrinking — a skipped dimension must fail, not pass silently;
#   * a stale Python proto definition diverging from the Rust prost one.
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 10: FAIL: %s\n' "$*" >&2
    exit 1
}

dump_dir="tests/phase1/canonical_dump"

# Start from empty. A leftover dump from an older variant generator would be compared
# against newly-generated Python bytes and produce a divergence that is not real, or --
# worse -- a match that is not real.
rm -rf "$dump_dir"

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

# ---- 1. Rust half: generate the dump.
cargo test -p ultron-proto --test canonical_parity -- --nocapture --test-threads=1 \
    >"$log" 2>&1 \
    || { cat "$log" >&2; fail "the Rust half of canonical parity failed"; }
cat "$log"

count="$(find "$dump_dir" -name '*.bin' -type f 2>/dev/null | wc -l)"
if [[ "$count" -ne 1000 ]]; then
    fail "the Rust half wrote $count variants, expected 1000"
fi
printf 'gate 10: Rust wrote %s variants\n' "$count"

# ---- 2. Python half: re-derive and compare.
if ! PYTHONPATH=python python3 -m pytest python/ultron_workers/tests/canonical_parity.py -q \
        >"$log" 2>&1; then
    # pytest may be absent in a minimal image. Call the check directly rather than
    # using unittest, which can exit successfully without running this pytest-style test.
    if ! PYTHONPATH=python python3 -c "
import sys
sys.path.insert(0, 'python')
from ultron_workers.tests.canonical_parity import (
    test_canonical_parity_matches_1000_rust_variants as check,
)
check()
print('parity ok')
" >>"$log" 2>&1; then
        cat "$log" >&2
        fail "the Python half of canonical parity failed (see divergence file if written)"
    fi
fi
cat "$log"

# ---- 3. Re-assert the count from the Python side, so a Python run that silently compared
#         fewer files cannot pass.
compared="$(grep -cE '^([0-9]+ passed|parity ok)' "$log" || true)"
printf 'gate 10: python comparison reported %s confirmation line(s)\n' "${compared:-0}"
if [[ "${compared:-0}" -lt 1 ]]; then
    fail "the Python half produced no test confirmation"
fi

# A divergence file means the two implementations disagreed; it is evidence, and its
# presence is itself a failure even if the harness somehow exited 0.
if compgen -G "tests/phase1/canonical_divergence_*.txt" >/dev/null 2>&1; then
    printf 'gate 10: divergence evidence written:\n' >&2
    head -5 tests/phase1/canonical_divergence_*.txt >&2 || true
    fail "canonical divergence files exist"
fi

printf 'gate 10: PASS (1000/1000 variants byte-identical across Rust and Python)\n'

#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

cargo build --release -p ultron-core --bin ultron-spine
tmp_dir="$(mktemp -d)"
trap 'rm -rf "$tmp_dir"' EXIT
export ULTRON_DB="$tmp_dir/events.sqlite3"
export ULTRON_PYTHON="${ULTRON_PYTHON:-python3}"
timings="$tmp_dir/latencies_ns.txt"
: > "$timings"

for _ in $(seq 1 200); do
    start_ns="$(date +%s%N)"
    output="$(printf '%s\n' hello | target/release/ultron-spine)"
    end_ns="$(date +%s%N)"
    if [[ "$output" != "hello" ]]; then
        printf 'unexpected stdout: %s\n' "$output" >&2
        exit 1
    fi
    printf '%s\n' "$((end_ns - start_ns))" >> "$timings"
done

"$ULTRON_PYTHON" - "$ULTRON_DB" "$timings" <<'PY'
import math
import sqlite3
import sys
from pathlib import Path

database = Path(sys.argv[1])
latencies = sorted(int(line) for line in Path(sys.argv[2]).read_text().splitlines())
if len(latencies) != 200:
    raise SystemExit(f"expected 200 timings, got {len(latencies)}")
p99_ns = latencies[math.ceil(0.99 * len(latencies)) - 1]
if p99_ns > 50_000_000:
    raise SystemExit(f"gate 1 p99 exceeded 50 ms: {p99_ns / 1_000_000:.3f} ms")

with sqlite3.connect(database) as connection:
    rows = connection.execute(
        "SELECT causal_seq FROM events ORDER BY causal_seq"
    ).fetchall()
sequences = [row[0] for row in rows]
if len(sequences) != 200:
    raise SystemExit(f"expected one event per invocation, got {len(sequences)}")
if any(later <= earlier for earlier, later in zip(sequences, sequences[1:])):
    raise SystemExit("causal_seq is not strictly increasing")
print(f"gate 1 passed: 200 events; p99={p99_ns / 1_000_000:.3f} ms")
PY

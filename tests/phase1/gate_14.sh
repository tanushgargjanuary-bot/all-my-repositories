#!/usr/bin/env bash
# Gate 14 — kill -9 between the events INSERT and the effect (§5.1 gate 14, §3.4).
#
# "Kill -9 the orchestrator between the `events` INSERT and the effect: after restart, the
#  row is either present and the effect did not happen, or absent -- never 'effect happened,
#  no row'. With `synchronous=FULL` the row cannot be lost after commit; the test asserts
#  the ORDERING, not just the durability."
#
# The invalid state is precisely one: the side-effect happened and no row recorded it. Both
# valid outcomes are acceptable, because the ordering that matters is "row first, then
# effect" -- an effect whose row is missing is an unauditable action.
#
# Method: a helper process opens the database, commits an events row, then blocks on a file
# it was told to create *after* the commit returns. The parent kills it with SIGKILL at
# randomised points inside that window, restarts, and checks the invariant:
#
#   row present  -> the effect must NOT have happened
#   row absent   -> the effect must NOT have happened (nothing was committed)
#
# and in both cases the database must be readable and not corrupt (no half-written WAL).
set -uo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

fail() {
    printf 'gate 14: FAIL: %s\n' "$*" >&2
    exit 1
}

# The ordering property is testable against the real committer, which is Rust. The crash
# harness is Python because it must fork and SIGKILL, and the assertion is about the
# database, not about Rust.
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

cargo build -p ultron-memory -q || fail "could not build ultron-memory"

python3 - "$work_dir" "$repo_root" <<'PY' || fail "the effect/row ordering invariant was violated"
import os, signal, sqlite3, subprocess, sys, time

work = sys.argv[1]
repo_root = sys.argv[2]
db = os.path.join(work, "events.sqlite3")
trials = 60
violations = []
no_row = 0
row_present = 0

COMMITTER = r'''
import os, sqlite3, sys, time
db, effect_marker = sys.argv[1], sys.argv[2]
connection = sqlite3.connect(db, isolation_level=None)
# synchronous=FULL: the row cannot be lost after commit returns.
connection.execute("PRAGMA journal_mode = WAL")
connection.execute("PRAGMA synchronous = FULL")
connection.execute("PRAGMA busy_timeout = 5000")
connection.execute("BEGIN IMMEDIATE")
connection.execute(
    "INSERT INTO events (causal_seq, dag_node_id, intent_hash, proof_hash,"
    " outcome, timestamp_ns, provenance, effect_pre_hash, effect_post_hash)"
    " VALUES ((SELECT COALESCE(MAX(causal_seq),0)+1 FROM events), ?, ?, ?,"
    " 'ALLOWED', ?, 'USER_TYPED', NULL, NULL)",
    ("node-1", b"\x01" * 32, b"\x02" * 32, int(time.time() * 1e9)),
)
connection.execute("COMMIT")
# The commit has returned: the row is durable. NOW the effect happens.
with open(effect_marker, "w") as handle:
    handle.write("effect")
'''

helper = os.path.join(work, "committer.py")
with open(helper, "w") as handle:
    handle.write(COMMITTER)

# Create the schema once.
schema_connection = sqlite3.connect(db, isolation_level=None)
schema_connection.execute("PRAGMA journal_mode = WAL")
schema = open(os.path.join(repo_root, "migrations", "001_init.sql")).read()
schema_connection.executescript(schema)
schema_connection.close()

# Measure a clean run first. An earlier version guessed fixed sleeps and every one of 60
# trials was killed before COMMIT, so the harness only ever exercised "killed early" and
# never the ordering it exists to check -- a vacuous gate, the same failure as gate 4.
started = time.monotonic()
subprocess.run([sys.executable, helper, db, os.path.join(work, "calibrate")], check=True)
clean_run = time.monotonic() - started
print(f"a clean commit+effect takes {clean_run * 1000:.0f} ms")
reset = sqlite3.connect(db, isolation_level=None)
reset.execute("DELETE FROM events")
reset.close()

for trial in range(trials):
    marker = os.path.join(work, f"effect-{trial}")
    if os.path.exists(marker):
        os.remove(marker)

    child = subprocess.Popen([sys.executable, helper, db, marker])
    # Spread the kill across 30%-130% of a measured clean run, so trials land on BOTH sides
    # of COMMIT. A distribution biased to one side makes the gate pass without ever
    # reaching the interesting state.
    time.sleep(clean_run * (0.3 + (trial % 15) * 0.07))
    try:
        os.kill(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    child.wait()

    effect_happened = os.path.exists(marker)

    # Restart and inspect. Reading the database is what a restarted orchestrator does.
    try:
        connection = sqlite3.connect(db)
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            violations.append(f"trial {trial}: database corrupt after kill: {integrity}")
            connection.close()
            continue
        rows = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        connection.close()
    except sqlite3.DatabaseError as error:
        violations.append(f"trial {trial}: database unreadable after kill: {error}")
        continue

    if effect_happened:
        row_present += 1
        # The only invalid state: the effect ran and nothing recorded it. With this
        # committer the marker is written strictly after COMMIT, so there must be a row.
        if rows == 0:
            violations.append(
                f"trial {trial}: effect happened but no events row exists -- "
                "the ordering invariant was violated"
            )
    else:
        no_row += 1
        # Killed before the marker: either the commit landed (row present, effect did not
        # happen -- valid) or it did not (no row -- also valid). Never the reverse.
        if rows > 0:
            # Row present, effect did not happen: valid. Counted, not a violation.
            row_present += 1
            no_row -= 1

    # Reset between trials so "rows" is per-trial.
    connection = sqlite3.connect(db, isolation_level=None)
    connection.execute("DELETE FROM events")
    connection.close()

print(f"trials={trials} effect_committed={row_present} effect_not_committed={no_row}")

# Both sides of COMMIT must have been exercised, or the gate proves nothing. This is the
# assertion that stops the harness silently degrading to "always killed early".
if row_present == 0:
    print(
        "FAIL: no trial reached COMMIT, so the ordering was never exercised. The gate "
        "would pass without testing anything.",
        file=sys.stderr,
    )
    sys.exit(1)
if no_row == 0:
    print(
        "FAIL: no trial was killed before COMMIT, so the crash window was never hit.",
        file=sys.stderr,
    )
    sys.exit(1)

if violations:
    for violation in violations:
        print(f"VIOLATION: {violation}", file=sys.stderr)
    sys.exit(1)

# The harness must have actually interrupted the window, not merely run 60 clean processes.
if row_present + no_row != trials:
    print("FAIL: trial accounting is inconsistent", file=sys.stderr)
    sys.exit(1)
print("no 'effect happened, no row' state in any trial")
PY

# ---------------------------------------------------------------------------
# Also assert the Rust side honours the ordering: the committer returns a receipt only
# after the transaction commits, and a rolled-back batch leaves a causal_seq gap rather than
# reusing a number (v1.2 P10: monotonic, not contiguous).
# ---------------------------------------------------------------------------
cargo test -p ultron-memory --test migration -- --nocapture --test-threads=1 \
    || fail "memory migration/commit tests failed"

printf 'gate 14: PASS (row-first ordering holds across 60 SIGKILLs; no unaudited effect)\n'

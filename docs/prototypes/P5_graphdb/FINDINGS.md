# P5 — SurrealDB vs SQLite for the causal graph

**Status: NOT RUN — cargo not installed.** Benchmark source written; nothing measured.

| Field | Value |
|---|---|
| Question | Does a native graph store beat SQLite for §2.4's depth-5 causal traversal over 1M edges? |
| Verdict | **NOT RUN** |
| Missing dependency | `cargo` / `rustc` (both absent; `crates.io`, `static.rust-lang.org` → HTTP 000 from this sandbox) |
| Probe | `benchmark.rs` — single file, `rusqlite` + `surrealdb` |
| Check command | `cargo --version` |

## Why NOT RUN

The benchmark needs a Rust toolchain to compile, and the two crate dependencies cannot be
fetched here. Writing it in Python with `sqlite3` (which *is* available) would measure only
the SQLite half and produce a ratio against nothing — worse than no number, because it would
look like progress.

## What the benchmark will measure

* **Graph**: 1,000,000 deterministic edges, `i → (7i+1) mod N`, no hot spots, bounded degree.
* **Query**: depth-5 traversal from 1,000 random start nodes; 100 warmup + 1,000 samples.
* **SQLite side**: the honest baseline is `WITH RECURSIVE` with an index on `from_id` — not a
  strawman, since that is the best SQLite can do without materialising the graph in memory.
* **SurrealDB side**: native `->edge->` chained traversal, in-memory engine (`kv-mem`), with
  the same edge data inserted in 10k-row batches.
* **Reported**: p50, p99, max in µs per engine, plus on-disk size for 1M edges.

## Why the criterion is a ratio, not a threshold

The brief asks for p99 of both engines; that is the right shape, because v2.0's question is
"replace SQLite?" and the answer depends on whether native traversal buys enough to justify
losing SQLite's single-writer serialisation (§2.4), `VACUUM INTO` compaction (§2.6.3 C8),
and the gate-15 schema checks. A 3× p99 win would not pay for re-deriving all of those. The
source file states this explicitly so the number is not later read as a pass/fail gate.

## Known weakness to fix before the run

The SurrealDB traversal query in `benchmark.rs` assumes a `node` table that the insert path
does not create (it writes `edge` records with `from_id`/`to_id`). It will need one of:

* a `node` table populated alongside `edge`, with `edge` as a RELATE edge table, or
* a rewrite of the walk to use `from_id`/`to_id` directly.

This is flagged rather than hidden: the first run is expected to fail on that mismatch, and
fixing it is a five-minute change *on a host with cargo*, not something that can be validated
here. A benchmark that silently measured the wrong query would be worse than NOT RUN.

## Non-findings

No performance claim of any kind about either engine. No claim that SurrealDB's single-writer
behaviour is compatible with §2.4 (untested, and a genuine risk if the answer is "adopt").

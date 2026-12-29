// P5 — SurrealDB vs SQLite for the causal graph: 1M edges, depth-5 traversal p99.
//
// CHECK COMMAND (run first):
//     cargo --version
// then:
//     cd docs/prototypes/P5_graphdb && cargo run --release
//
// Requires: cargo (absent on the authoring host), plus network access to crates.io on
// first build (unreachable from the authoring sandbox: static.rust-lang.org -> 000).
//
// This is a single-file benchmark with no Cargo.toml on purpose: run it as
//     cargo script benchmark.rs          # cargo >= 1.79 with the script runner, or
//     rustc --edition 2021 -O benchmark.rs -L target/debug/deps --extern ...
// On the target host the simplest path is: cargo init --bin && paste this into src/main.rs
// and add the two deps:
//     sqlite = "0.32"            # or rusqlite with bundled feature
//     surrealdb = { version = "2", features = ["kv-mem"] }
//
// Measured quantity: p99 of a depth-5 traversal over 1,000,000 causal edges, per engine.
// PASS is not binary here — the deliverable is the ratio. Record both p50/p99 and the
// on-disk size, because the decision (§2.4 replace SQLite?) hinges on the ratio, not on a
// threshold.

use std::time::Instant;

const N_EDGES: usize = 1_000_000;
const DEPTH: usize = 5;
const WARMUP: usize = 100;
const SAMPLES: usize = 1_000;

/// Deterministic graph: edge i points from i to (i * 7 + 1) % N_EDGES, giving a
/// pseudo-random structure with no hot spots and a bounded out-degree.
fn build_edges() -> Vec<(u64, u64)> {
    (0..N_EDGES as u64)
        .map(|i| (i, (i.wrapping_mul(7).wrapping_add(1)) % N_EDGES as u64))
        .collect()
}

fn pct(sorted: &[u128], p: f64) -> u128 {
    let idx = ((sorted.len() as f64) * p).floor() as usize;
    sorted[idx.min(sorted.len() - 1)]
}

fn report(name: &str, mut samples: Vec<u128>) {
    samples.sort_unstable();
    println!(
        "{name}: p50 {} us, p99 {} us, max {} us  (n={})",
        pct(&samples, 0.50) / 1000,
        pct(&samples, 0.99) / 1000,
        samples.last().copied().unwrap_or(0) / 1000,
        samples.len()
    );
}

// ------------------------------------------------------------------ SQLite baseline
fn sqlite_bench(edges: &[(u64, u64)]) -> Vec<u128> {
    // Recursive CTE flattening a depth-5 walk. This is the honest comparison: SQLite
    // cannot do a graph walk natively, so the baseline is a WITH RECURSIVE query with an
    // index on (from_id) — the best SQLite can do without loading the graph into memory.
    let mut conn = rusqlite::Connection::open_in_memory().expect("open");
    conn.execute_batch(
        "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
         CREATE TABLE edge (from_id INTEGER NOT NULL, to_id INTEGER NOT NULL);
         CREATE INDEX ix_edge_from ON edge(from_id);",
    )
    .expect("schema");
    let tx = conn.transaction().expect("tx");
    {
        let mut ins = tx.prepare("INSERT INTO edge VALUES (?1, ?2)").expect("prep");
        for (f, t) in edges {
            ins.execute((f, t)).expect("insert");
        }
    }
    tx.commit().expect("commit");

    let mut stmt = conn
        .prepare(
            "WITH RECURSIVE walk(id, depth) AS (
                 SELECT ?1, 0
                 UNION ALL
                 SELECT e.to_id, w.depth + 1 FROM edge e JOIN walk w ON e.from_id = w.id
                 WHERE w.depth < ?2
             ) SELECT COUNT(*) FROM walk;",
        )
        .expect("prep walk");

    let mut samples = Vec::with_capacity(SAMPLES);
    for i in 0..(WARMUP + SAMPLES) {
        let start = edges[i % edges.len()].0;
        let t0 = Instant::now();
        let _n: i64 = stmt
            .query_row((start, DEPTH as i64), |r| r.get(0))
            .expect("query");
        let dt = t0.elapsed().as_nanos();
        if i >= WARMUP {
            samples.push(dt);
        }
    }
    samples
}

// -------------------------------------------------------------------- SurrealDB
async fn surreal_bench(edges: &[(u64, u64)]) -> Vec<u128> {
    use surrealdb::engine::local::Mem;
    use surrealdb::Surreal;

    let db = Surreal::new::<Mem>(()).await.expect("open");
    db.use_ns("ultron").use_db("p5").await.expect("ns/db");

    // batched insert: 1M CREATEd edges in chunks, or this takes hours
    for chunk in edges.chunks(10_000) {
        let mut q = String::from("INSERT INTO edge [");
        for (i, (f, t)) in chunk.iter().enumerate() {
            if i > 0 {
                q.push(',');
            }
            q.push_str(&format!("{{ from_id: {f}, to_id: {t} }}"));
        }
        q.push_str("];");
        db.query(q).await.expect("insert");
    }
    db.query("DEFINE INDEX ix_edge_from ON TABLE edge FIELDS from_id;")
        .await
        .expect("index");

    // SurrealDB walks graphs natively with `->edge->`; depth 5 is a chained traversal.
    let walk = format!(
        "SELECT count() FROM (SELECT ->edge->node{} AS path FROM node WHERE from_id = $start GROUP ALL);",
        "->edge".repeat(DEPTH - 1)
    );

    let mut samples = Vec::with_capacity(SAMPLES);
    for i in 0..(WARMUP + SAMPLES) {
        let start = edges[i % edges.len()].0;
        let t0 = Instant::now();
        let _ = db
            .query(&walk)
            .bind(("start", start))
            .await
            .expect("walk");
        let dt = t0.elapsed().as_nanos();
        if i >= WARMUP {
            samples.push(dt);
        }
    }
    samples
}

fn main() {
    let edges = build_edges();
    println!("P5 — causal graph benchmark: {N_EDGES} edges, depth {DEPTH}");
    println!("samples: {SAMPLES} (after {WARMUP} warmup)");

    let s = sqlite_bench(&edges);
    report("sqlite  recursive-CTE", s);

    let rt = tokio::runtime::Runtime::new().expect("runtime");
    let r = rt.block_on(surreal_bench(&edges));
    report("surrealdb native walk", r);

    println!();
    println!("Record BOTH lines above in FINDINGS.md. The decision is the ratio of p99,");
    println!("not a pass/fail threshold. Also record on-disk size for 1M edges.");
    println!("If SurrealDB is not within ~2x of SQLite, replacing §2.4's store is not");
    println!("justified by traversal performance alone.");
}

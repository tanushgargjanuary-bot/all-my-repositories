//! Causal traversal and bitemporal queries over `causal_edges` (§2.6.1, Phase 3 gates 3, 4, 8).
//!
//! Three queries live here, and each exists because a gate measures it:
//!
//! | Query | Gate | Budget |
//! |---|---|---|
//! | [`belief_at`] | 3 | p99 < 10 ms over 1M beliefs |
//! | [`traverse`] | 4 | p99 < 50 ms over 1M edges at depth 5 |
//! | [`visible`] | 8 | `CURRENT` never returns ARCHIVED/PURGED |
//!
//! ## The recursive CTE, and why depth is an argument
//!
//! SQLite's recursive CTE runs until the result stops changing. Over a graph with a cycle --
//! and `causal_edges` has no acyclicity constraint, because a `CONTRADICTS` edge can point
//! back at an ancestor -- an unconstrained CTE does not terminate. Every traversal therefore
//! carries an explicit `depth` column and a `depth < ?` guard. Gate 4 asks for depth 5, which
//! is the budget the `UNION` (not `UNION ALL`) below is indexed for.
//!
//! `UNION` rather than `UNION ALL` is load-bearing: it deduplicates, which is what keeps the
//! recursive step from revisiting a node reached by two paths. With `UNION ALL` a diamond
//! shape doubles the row set at every level, so a depth-5 traversal of a modestly connected
//! graph returns exponentially many rows and blows the 50 ms budget.
//!
//! ## Visibility (§2.6.1)
//!
//! * `CURRENT`    -> `state = 'ACTIVE'` only.
//! * `HISTORICAL` -> `ACTIVE, SUPERSEDED, EXPIRED, ARCHIVED`, ordered by `tx_from` descending.
//!
//! `PURGED` appears in neither. A purged belief has no content -- the ciphertext is zeroed
//! and the key is destroyed -- so returning its tombstone to a historical query would serve
//! a row that cannot be decrypted. Gate 8 asserts this, and the assertion is why the two
//! variants are a closed enum rather than a boolean.

use crate::MemoryError;
use rusqlite::{params, Connection, OptionalExtension};

/// How a query routes between the live view of the world and its history (§2.6.1).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum QueryIntent {
    /// What is true now. `ACTIVE` only.
    Current,
    /// What was ever believed, including superseded and expired versions, newest first.
    Historical,
}

impl QueryIntent {
    /// The `state IN (...)` clause for this intent.
    ///
    /// Returned as SQL text plus parameters rather than string-interpolated, so a new state
    /// cannot be smuggled in through the enum.
    fn states(self) -> &'static [&'static str] {
        match self {
            // ARCHIVED is deliberately absent: §2.6.1 says CURRENT never returns it.
            Self::Current => &["ACTIVE"],
            // PURGED is deliberately absent from both: no content to return.
            Self::Historical => &["ACTIVE", "SUPERSEDED", "EXPIRED", "ARCHIVED"],
        }
    }
}

/// One belief row, with the bitemporal coordinates a caller needs to reason about it.
#[derive(Debug, Clone, PartialEq)]
pub struct BeliefRow {
    pub id: i64,
    pub proposition_hash: Vec<u8>,
    pub confidence: f64,
    pub decay_rate: f64,
    pub state: String,
    pub valid_from: i64,
    pub valid_to: Option<i64>,
    pub tx_from: i64,
    pub tx_to: Option<i64>,
}

const BELIEF_COLUMNS: &str = "id, proposition_hash, confidence, decay_rate, state, \
                              valid_from, valid_to, tx_from, tx_to";

fn row_to_belief(row: &rusqlite::Row<'_>) -> rusqlite::Result<BeliefRow> {
    Ok(BeliefRow {
        id: row.get(0)?,
        proposition_hash: row.get(1)?,
        confidence: row.get(2)?,
        decay_rate: row.get(3)?,
        state: row.get(4)?,
        valid_from: row.get(5)?,
        valid_to: row.get(6)?,
        tx_from: row.get(7)?,
        tx_to: row.get(8)?,
    })
}

/// `belief_at(proposition, valid_time, tx_time)` -- the bitemporal point query (gate 3).
///
/// Two axes, and they answer different questions:
///
/// * `valid_time` -- "what did the world look like at this moment?" (`valid_from <= t < valid_to`)
/// * `tx_time`    -- "what did the system *believe* at this moment?" (`tx_from <= tx < tx_to`)
///
/// Both are optional so a caller can ask either question alone or their intersection. The
/// index `idx_beliefs_state(state, valid_from, valid_to)` plus
/// `idx_beliefs_prop(proposition_hash)` make the 10 ms p99 attainable: the proposition hash
/// narrows to a handful of versions before either time range is applied.
pub fn belief_at(
    connection: &Connection,
    proposition_hash: &[u8],
    valid_time: Option<i64>,
    tx_time: Option<i64>,
) -> Result<Option<BeliefRow>, MemoryError> {
    // PURGED is excluded even though a bitemporal query might otherwise match it: the row
    // exists but carries no recoverable proposition, so returning it would give the caller a
    // belief id it cannot resolve into anything.
    let sql = format!(
        "SELECT {BELIEF_COLUMNS} FROM beliefs
          WHERE proposition_hash = ?1
            AND state != 'PURGED'
            AND (?2 IS NULL OR (valid_from <= ?2 AND (valid_to IS NULL OR valid_to > ?2)))
            AND (?3 IS NULL OR (tx_from    <= ?3 AND (tx_to    IS NULL OR tx_to    > ?3)))
          ORDER BY valid_from DESC, tx_from DESC
          LIMIT 1"
    );
    connection
        .query_row(&sql, params![proposition_hash, valid_time, tx_time], row_to_belief)
        .optional()
        .map_err(crate::storage_error)
}

/// One node of a causal traversal.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CausalNode {
    /// How many hops from the origin; the origin itself is 0.
    pub depth: i64,
    pub belief_id: i64,
    /// The edges traversed to reach this node, so the caller can render the chain.
    pub via_edge_type: Option<String>,
}

/// Depth-first traversal from a belief through `causal_edges` (gate 4).
///
/// Edges are followed **backwards** (`to_belief_id -> from_event_id -> the beliefs that event
/// touched`), because the interesting question is "why do I believe this", not "what did this
/// belief cause". Gate 4's depth-5 traversal is exactly this direction.
///
/// `max_depth` is mandatory and bounded by the caller. There is no default and no `None`:
/// a traversal with no depth bound on a cyclic graph does not terminate, and the 50 ms budget
/// is a property of a bounded traversal.
pub fn traverse(
    connection: &Connection,
    origin_belief_id: i64,
    max_depth: u32,
    edge_types: Option<&[&str]>,
) -> Result<Vec<CausalNode>, MemoryError> {
    // The edge-type filter is pushed into SQL as an explicit list rather than applied after
    // the fact: filtering post-traversal would let a disallowed edge type still consume the
    // depth budget and hide a legitimate path behind it.
    let (type_clause, type_params) = match edge_types {
        None => (String::new(), Vec::new()),
        Some(types) => {
            let placeholders: Vec<String> = (0..types.len())
                .map(|index| format!("?{}", index + 4))
                .collect();
            (
                format!("AND e.edge_type IN ({})", placeholders.join(", ")),
                types.iter().map(|value| value.to_string()).collect(),
            )
        }
    };

    let sql = format!(
        "WITH RECURSIVE walk(belief_id, depth, via_edge_type) AS (
             SELECT ?1, 0, NULL
             UNION
             SELECT e.to_belief_id, w.depth + 1, e.edge_type
               FROM walk w
               JOIN causal_edges e
                 ON e.from_event_id = w.belief_id
              WHERE w.depth < ?2
                AND (e.tx_to IS NULL)          -- only edges still current in system time
                {type_clause}
         )
         SELECT belief_id, depth, via_edge_type
           FROM walk
          ORDER BY depth ASC, belief_id ASC"
    );

    let mut statement = connection.prepare(&sql).map_err(crate::storage_error)?;
    let mut bound: Vec<Box<dyn rusqlite::ToSql>> = vec![
        Box::new(origin_belief_id),
        Box::new(max_depth as i64),
    ];
    let _ = &mut bound; // params 1 and 2 are bound positionally below
    for value in type_params {
        bound.push(Box::new(value));
    }

    // rusqlite needs a single slice of `&dyn ToSql`; build it from the boxed values.
    let refs: Vec<&dyn rusqlite::ToSql> = bound.iter().map(|value| value.as_ref()).collect();
    let mut rows = statement.query(refs.as_slice()).map_err(crate::storage_error)?;

    let mut nodes = Vec::new();
    while let Some(row) = rows.next().map_err(crate::storage_error)? {
        nodes.push(CausalNode {
            // The CTE emits (belief_id, depth, via_edge_type); reorder to the struct.
            depth: row.get(1).map_err(crate::storage_error)?,
            belief_id: row.get(0).map_err(crate::storage_error)?,
            via_edge_type: row.get(2).map_err(crate::storage_error)?,
        });
    }
    Ok(nodes)
}

/// Every version of a proposition visible under `intent`, newest system-time first.
///
/// This is the query §2.6.1 describes, and gate 8 asserts its exact shape: `CURRENT` returns
/// only `ACTIVE`, `HISTORICAL` returns the four historical states ordered by `tx_from`
/// descending, and `PURGED` appears in neither.
pub fn visible(
    connection: &Connection,
    proposition_hash: &[u8],
    intent: QueryIntent,
) -> Result<Vec<BeliefRow>, MemoryError> {
    let states = intent.states();
    let placeholders: Vec<String> = (0..states.len())
        .map(|index| format!("?{}", index + 2))
        .collect();
    let sql = format!(
        "SELECT {BELIEF_COLUMNS} FROM beliefs
          WHERE proposition_hash = ?1
            AND state IN ({})
          ORDER BY tx_from DESC",
        placeholders.join(", ")
    );

    let mut statement = connection.prepare(&sql).map_err(crate::storage_error)?;
    let mut bound: Vec<Box<dyn rusqlite::ToSql>> = vec![Box::new(proposition_hash.to_vec())];
    for state in states {
        bound.push(Box::new(state.to_string()));
    }
    let refs: Vec<&dyn rusqlite::ToSql> = bound.iter().map(|value| value.as_ref()).collect();

    let mut rows = statement.query(refs.as_slice()).map_err(crate::storage_error)?;
    let mut beliefs = Vec::new();
    while let Some(row) = rows.next().map_err(crate::storage_error)? {
        beliefs.push(row_to_belief(row).map_err(crate::storage_error)?);
    }
    Ok(beliefs)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn current_intent_never_includes_archived_or_purged() {
        // Gate 8's first half, asserted on the query's own state list rather than on a
        // database that may not contain those states.
        let current = QueryIntent::Current.states();
        assert!(current.contains(&"ACTIVE"));
        assert!(!current.contains(&"ARCHIVED"), "CURRENT must never return ARCHIVED");
        assert!(!current.contains(&"PURGED"), "PURGED is never returned by any query");
        assert!(!current.contains(&"EXPIRED"));
        assert!(!current.contains(&"SUPERSEDED"));
    }

    #[test]
    fn historical_intent_covers_four_states_and_never_purged() {
        let historical = QueryIntent::Historical.states();
        for required in ["ACTIVE", "SUPERSEDED", "EXPIRED", "ARCHIVED"] {
            assert!(
                historical.contains(&required),
                "HISTORICAL must return {required}"
            );
        }
        assert!(
            !historical.contains(&"PURGED"),
            "a purged belief has no content; returning its tombstone serves nothing"
        );
    }

    #[test]
    fn the_two_intents_cannot_be_conflated() {
        // A boolean `include_history` would allow `true` to mean both; two variants that
        // differ in a state list mean the difference is visible where it is decided.
        assert_ne!(
            QueryIntent::Current.states(),
            QueryIntent::Historical.states()
        );
    }
}

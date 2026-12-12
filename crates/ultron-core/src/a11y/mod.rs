//! Accessibility-tree provenance classification (§4.7, Phase 2 gates 7 and 8).
//!
//! `ultron_workers.a11y` reads the AT-SPI2 tree and must label every node with a provenance
//! tag *before* the orchestrator will authorize anything touching it. That labelling is a
//! security boundary, not a convenience: `file.write`, `ui.send`, `ui.delete` and
//! `exec.shell` are all forbidden for `remote-content` (§4.3), so a node that should have
//! been tagged `remote-content` but was tagged `app-rendered` becomes a way to make the agent
//! send messages on a stranger's behalf.
//!
//! ## The two properties that make this safe
//!
//! 1. **Fail closed.** Any exception anywhere in classification yields `RemoteContent`. §4.7
//!    states the trade explicitly: "a missed `app-rendered` tag is acceptable; a missed
//!    `remote-content` tag is a security failure." Gate 8 injects a malformed node and
//!    asserts the tag is `remote-content`.
//! 2. **Topology wins over heuristics.** The ancestor scan runs first and returns
//!    immediately. A `TextInput` inside a `WebArea` is remote content even if it is focused
//!    and the user typed two seconds ago: the *focus* is real, but the *content* being acted
//!    on came from a web page. Reordering these steps is the single most likely way to break
//!    this module, which is why the order is asserted by a test.
//!
//! ## Why this is Rust and not Python
//!
//! §5.2 names `ultron_workers.a11y` (Python) as the AT-SPI2 reader. The *classifier* lives
//! here because the decision is security-critical and must be shared with the Rust
//! orchestrator that does the authorizing: two implementations of this predicate would drift,
//! and the one that drifts toward `app-rendered` is a vulnerability. The Python worker reads
//! the tree and calls into this logic; it does not decide.

pub mod tree;

pub use tree::{
    classify, classify_with_origin, classify_wire, exceeds_nesting, is_system_app, parse_node,
    A11yNode, NodeRole, OriginContext, ProvenanceTag, CLASSIFIER_MAX_DEPTH, KEYBOARD_RECENCY_NS,
    MAX_FRAME_NESTING, SYSTEM_APPS,
};

# odp-scanner

Optional std-only Rust accelerator for ODP's bounded local directory
inventory (`odp_core.local_discovery`). It is deliberately **not** a
rewrite of the control plane: Python owns validation, limits, and every
safety decision, keeps its own reference scanner forever, validates this
binary's output line by line, and falls back to Python on any doubt.

## Why this one function

Measured on the development machine (2026-12-25), the Python inventory
scan of this repository (1,675 entries) took ~19 ms. That is already fast
at this scale; the Rust helper earns its place on very large trees
(100k+ entries, slow/network filesystems, repeated portfolio sweeps),
where syscall overhead dominates and a compiled walker is typically
several times faster and steadier. No speed claim is made for small
trees — see `docs/RUST_PORT_PLAN.md` for the measurement rules this
follows. If a future profile shows the scan is not the bottleneck, the
correct action is to delete this crate, not to expand it.

## Build (no dependencies, works offline)

```bash
cargo build --release --manifest-path crates/odp-scanner/Cargo.toml
cargo test --manifest-path crates/odp-scanner/Cargo.toml
```

The binary lands at `crates/odp-scanner/target/release/odp-scanner`.
Python discovers it automatically (override with `ODP_SCANNER_BIN`,
disable with `ODP_DISABLE_RUST_SCANNER=1`). With no binary present the
Python scanner runs unchanged — that is the default for every existing
install, and the test suite covers it.

## Contract

```
odp-scanner scan --root <path> --max-depth <1..64> --max-entries <1..100000>
```

Stdout is JSON Lines: one `{"path","kind","size_bytes","modified_at_ns"}`
object per entry, then a final
`{"summary":{"partial":bool,"warnings":[...]}}` line. Warning strings are
shared exactly with the Python scanner. Exit code 2 means invalid
invocation/root. Symlinks are never followed; non-UTF-8 names are
reported with a warning that forces the Python fallback path (see
`src/main.rs` module docs for the full semantics).

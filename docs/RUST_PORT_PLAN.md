# Moving one slow function from Python to Rust

This is the plan for the only approach that works: **not** "rewrite the program in
Rust", but "move the one function the clock picks, keep the Python version, prove
the two agree".

**Status: measured, not implemented.** There is no Rust toolchain in the agent's
sandbox (`rustc` and `cargo` are both absent, and `static.rust-lang.org` is not
reachable), so no Rust in this repository has ever been compiled. Anything below
marked *to build* is unverified by construction, and saying otherwise would be
the exact mistake the catalogue warns about.

---

## 0. What we already know, measured

The triage tool was run over Ultron's `core/` (885 functions):

- 68 classified `port`, 195 `measure`, the rest `leave`.
- The best *pure* candidate — no GUI, no dynamic lookup, no I/O — is
  `core/fuzzy.py:60 damerau_levenshtein`: 4 loops, depth 2, 38 arithmetic ops.
- **Measured** on this machine: **0.57 ms per call** for two 40-character
  strings. Ultron uses fuzzy matching on app names and speech transcripts, where
  strings are short — so the realistic figure is a few microseconds per call.

That last point is the whole decision. A few microseconds per call, called a few
hundred times per interaction, is not a bottleneck. **Porting it would be work
that makes the codebase worse for no measurable gain.** The honest recommendation
for `damerau_levenshtein` is: *do not port it*.

So this document is a **worked example** of the procedure, using a real function
Ultron actually has — and its conclusion is "no", which is the correct output of
a measurement done properly. When a genuinely slow function turns up, the same
five steps apply.

---

## 1. Find it with the clock, not with a hunch

```
python tools/rust_port_candidates.py scan <ultron>/core --json candidates.json
python tools/rust_port_candidates.py time --module core.fuzzy --func damerau_levenshtein \
       --args aaaa...,bbbb... --repeats 5
```

Rule: **no port without a number.** If the function does not appear at the top of
a profile of the real workload, porting it is a hobby, not an optimisation.
Prefer a profiler (`python -m cProfile`, or `py-spy` on a running app) over
static guesses: the triage tool narrows the field, it does not pick the winner.

## 2. Decide whether Rust is even the right answer

Check these in order — each one is cheaper than writing Rust:

1. **Is the algorithm wrong?** A better algorithm in Python usually beats the same
   algorithm in Rust. The 0.57 ms above is a 40×40 matrix; a length filter or an
   early-exit would remove most calls entirely.
2. **Is it called needlessly?** Caching one pure function often wins outright.
3. **Is it I/O bound?** Then no language change helps.
4. **Only then:** is it CPU-bound, pure, and called often? That is the Rust case.

## 3. Write the Rust side

One small crate, one function, no cleverness. Using `PyO3`, which lets Python call
Rust directly:

```toml
# Cargo.toml  — to build, untested here
[package]
name = "ultron_fast"
version = "0.1.0"
edition = "2021"

[lib]
name = "ultron_fast"
crate-type = ["cdylib"]

[dependencies]
pyo3 = { version = "0.23", features = ["extension-module"] }
```

```rust
// src/lib.rs — to build, untested here
use pyo3::prelude::*;

/// Same contract as core/fuzzy.py:damerau_levenshtein.
/// Returns `None` when the caller must fall back (over budget), so the Rust
/// version can never silently disagree with Python on the approximate case.
#[pyfunction]
fn damerau_levenshtein(a: &str, b: &str) -> Option<usize> {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    if a == b { return Some(0); }
    if a.is_empty() { return Some(b.len()); }
    if b.is_empty() { return Some(a.len()); }
    let (m, n) = (a.len(), b.len());
    let maxdist = m + n;
    let mut d = vec![vec![0usize; n + 2]; m + 2];
    d[0][0] = maxdist;
    for i in 0..=m { d[i + 1][0] = maxdist; d[i + 1][1] = i; }
    for j in 0..=n { d[0][j + 1] = maxdist; d[1][j + 1] = j; }
    let mut last_row = std::collections::HashMap::new();
    for i in 1..=m {
        let mut last_col = 0;
        for j in 1..=n {
            let k = *last_row.get(&b[j - 1]).unwrap_or(&0);
            let l = last_col;
            let cost = if a[i - 1] == b[j - 1] { last_col = j; 0 } else { 1 };
            d[i + 1][j + 1] = (d[i][j] + cost)
                .min(d[i + 1][j] + 1)
                .min(d[i][j + 1] + 1)
                .min(d[k][l] + (i - k - 1) + 1 + (j - l - 1));
        }
        last_row.insert(a[i - 1], i);
    }
    Some(d[m + 1][n + 1])
}

#[pymodule]
fn ultron_fast(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(damerau_levenshtein, m)?)?;
    Ok(())
}
```

Three things matter in that sketch and each is a trap:

- **`Vec<char>`, not `&[u8]`.** Python strings are sequences of code points.
  Indexing UTF-8 bytes would give wrong answers for non-ASCII text — and this
  function is used on *speech transcripts*, which are full of it.
- **`Option<usize>` for the budget case.** The Python version returns an
  approximation for overlong inputs; the Rust version must be able to say "ask
  Python" rather than inventing its own answer.
- **No `unwrap()` on anything that can fail.** A panic across the FFI boundary is
  an abort, not an exception.

## 4. Connect it without changing callers

```python
# core/fuzzy.py — the pattern, not a change I have made
try:
    from ultron_fast import damerau_levenshtein as _fast_dl
except ImportError:          # the wheel is not built: Python answers, as today
    _fast_dl = None

def damerau_levenshtein(a: str, b: str) -> int:
    if _fast_dl is not None:
        fast = _fast_dl(a, b)
        if fast is not None:
            return fast
    # ...existing Python body unchanged, which stays the reference...
```

The Python body **stays**, permanently. It is the reference implementation and the
fallback for machines where the wheel is missing. Deleting it is how a project
ends up unable to run without a build step.

## 5. Prove the two agree — the part that is usually skipped

This is where a port becomes trustworthy, and it needs no Rust on my side to
specify:

1. **Differential testing.** Generate thousands of pairs — ASCII, Devanagari,
   emoji, empty strings, strings over the cell budget, identical strings — and
   assert `fast(a, b) == python(a, b)` for every one, including the `None`
   fallback path.
2. **Property tests** (the project already uses `hypothesis`): distance is zero
   only for equal strings, symmetric, and never exceeds `max(len(a), len(b))`.
3. **A benchmark in CI**, so "faster" is a recorded number, not a claim.
4. **A missing-wheel test**: uninstall the Rust module and confirm the Python
   fallback still passes the whole existing suite.

Only after 1–4 does the port count as done. A port that is faster but differs by
one on some input is a bug with a speed benefit.

---

## 6. Can Ultron build a wheel for a Windows laptop?

Yes, and this is the part that decides whether the work is worth it at all:

- Publishing prebuilt wheels for Windows + Python 3.11–3.13 needs a build machine
  or CI. `maturin` does this well, and GitHub Actions can produce the wheels for
  free on a public repository.
- Otherwise every user (including the owner) needs a Rust toolchain installed to
  build it locally, which is a much worse experience than the speed-up is worth.
- **A Python-only fallback is therefore mandatory**, and is step 4 above.

## 7. When *not* to do any of this

- When the function is called rarely (the measured case here).
- When the time is in the GUI, the audio device, or the network.
- When the function is 3 lines with no loop: FFI call overhead can be larger than
  the work.
- When the "slow" feeling comes from startup, imports, or model latency. Rust
  fixes none of those.

## 8. What is actually recommended for Ultron

1. Profile the real workload first (`py-spy` on a running session).
2. If a hot spot is pure and arithmetic, port **that one**, with steps 1–5.
3. If no hot spot is pure and arithmetic, the answer is **no Rust**, and that is
   a good outcome: it saved a build pipeline, a fallback path and a whole class of
   "works on my machine" bugs.

## 9. First pilot in this repository: the local inventory scan (2026-12-25)

The owner asked for Rust only where it makes sense — the small fraction of
code that does most of the repeated work — not a rewrite. Applying §1–§5 to
*this* repo (not Ultron):

- **Measured first:** the Python bounded inventory scan
  (`odp_core.local_discovery`) took ~19 ms for this repository's 1,675
  entries and `repo_analyzer` ~5 ms; the rest of the control plane is
  network/SQLite/policy-bound. There is no CPU hot spot at this scale, and
  this pilot does not pretend otherwise.
- **Chosen slice:** that same inventory scan, because it is the one job
  repeated over whole trees (every local project registration), it is pure
  metadata in/out with a crisp contract, and a compiled walker is expected
  to win on very large trees and slow filesystems — the case the Python
  timing above cannot show. Expected gain on small trees: negligible, and
  that is fine.
- **Implemented:** `crates/odp-scanner/` — a std-only (zero-dependency,
  offline-buildable) Rust binary emitting the Python scanner's exact
  entries/warnings as JSON Lines. Python keeps its reference scanner,
  validates the Rust output strictly (shape, types, root-relative paths,
  duplicates, limits), and falls back to Python on any doubt, on
  entry-limit partials (cut point is traversal-dependent), and on
  non-UTF-8 names. `ODP_DISABLE_RUST_SCANNER=1` disables it;
  `ODP_SCANNER_BIN` overrides discovery.
- **Proof:** `tests/test_rust_scanner.py` covers the output validator and
  the no-binary fallback without a toolchain, and full Rust/Python parity
  when the binary exists. The CI `rust-scanner` job builds the crate and
  runs those parity tests, so compilation is verified where a toolchain
  exists. The authoring sandbox for this change had no `cargo`/`rustc`
  and no route to one (see the status note at the top of this document),
  so local parity remains *specified and CI-run*, not locally measured.
- **Not done, deliberately:** no safety/policy/SQLite/GitHub logic was
  ported, and the Python scanner was not deleted. Per §3–§5, expanding
  beyond this one function requires a new profile showing a pure,
  CPU-bound bottleneck — not enthusiasm.

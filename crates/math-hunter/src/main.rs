//! math-hunter: covering-array and boundary-value engine for
//! `tools/math_bug_hunter.py`.
//!
//! The Python hunter does all subject-coupled work (AST mining, in-process
//! execution, mutant patching). This binary only accelerates the two pure
//! combinatorial kernels, on *indices* only — no subject values cross the
//! boundary, and Python recounts coverage from the returned rows, so this
//! engine is never trusted blindly:
//!
//! Protocol (one command per invocation, stdin -> stdout whitespace tokens):
//!
//!   BOUNDARIES <n_int> <int...> <n_bits> <bits...>
//!       -> <n_out_int> <int...> <n_out_bits> <bits...>
//!       per int c: c-1, c, c+1 (i128 arithmetic)
//!       per float-bits b: b, nextafter(+inf), nextafter(-inf) (IEEE bit step)
//!
//!   COVER <seed> <t> <size...>
//!       -> "ROWS <n>" followed by n lines of space-separated row indices,
//!          a greedy t-way covering array over the given domain sizes,
//!          or the single token "TOOLARGE" when the domain exceeds caps
//!          (the caller then falls back to its own generator).
//!
//! Malformed input exits 2; the caller treats any failure as "absent" and
//! uses the pure-Python path, exactly like crates/odp-scanner.

use std::collections::HashSet;
use std::io::{self, Read};

/// Caps keeping every reply bounded and fast. Hunter-shaped domains are
/// orders of magnitude below these; exceeding them yields TOOLARGE.
const MAX_DIMS: usize = 8; // tuple packing below uses 16 bits per dimension
const MAX_SIZE: u64 = 65_535;
const MAX_TUPLES: u64 = 4_000_000;
const ENUM_CARTESIAN_CAP: u64 = 200_000;
const SAMPLES_PER_ROUND: usize = 4_096;

// ---------------------------------------------------------------------------
// Small deterministic PRNG (xorshift64*). Only used for tie-breaking and
// candidate sampling in COVER; seeded by the caller, so output is
// reproducible for a given seed independent of HashSet iteration order.
// ---------------------------------------------------------------------------

struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Rng {
        // Avoid the fixed point at 0 and decorrelate nearby seeds.
        let mut s = seed ^ 0xA076_1D64_78BD_642F;
        if s == 0 {
            s = 0x9E37_79B9_7F4A_7C15;
        }
        Rng(s)
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    fn below(&mut self, n: u64) -> u64 {
        if n <= 1 {
            0
        } else {
            self.next_u64() % n
        }
    }
}

// ---------------------------------------------------------------------------
// BOUNDARIES
// ---------------------------------------------------------------------------

/// IEEE-754 nextafter by bit stepping (sign-magnitude representation).
/// Matches Python's `math.nextafter` bit-for-bit on all inputs, including
/// signed zeros, infinities and NaNs.
fn nextafter_bits(bits: u64, toward_pos_inf: bool) -> u64 {
    let f = f64::from_bits(bits);
    if f.is_nan() {
        return bits;
    }
    if f == f64::INFINITY {
        return if toward_pos_inf { bits } else { f64::MAX.to_bits() };
    }
    if f == f64::NEG_INFINITY {
        return if toward_pos_inf { (-f64::MAX).to_bits() } else { bits };
    }
    if f == 0.0 {
        // Smallest subnormal with the requested sign.
        return if toward_pos_inf {
            1
        } else {
            0x8000_0000_0000_0001
        };
    }
    let negative = (bits >> 63) != 0;
    if negative {
        // Magnitude shrinks toward +inf, grows toward -inf.
        if toward_pos_inf { bits - 1 } else { bits + 1 }
    } else if toward_pos_inf {
        bits + 1
    } else {
        bits - 1
    }
}

fn cmd_boundaries(tokens: &[&str]) -> Result<String, String> {
    let mut it = tokens[1..].iter();
    let ni: usize = it
        .next()
        .ok_or("BOUNDARIES: missing int count")?
        .parse()
        .map_err(|_| "BOUNDARIES: bad int count")?;
    let mut ints: Vec<i128> = Vec::with_capacity(ni);
    for _ in 0..ni {
        let s = it.next().ok_or("BOUNDARIES: missing int")?;
        ints.push(s.parse().map_err(|_| "BOUNDARIES: bad int")?);
    }
    let nf: usize = it
        .next()
        .ok_or("BOUNDARIES: missing float count")?
        .parse()
        .map_err(|_| "BOUNDARIES: bad float count")?;
    let mut float_bits: Vec<u64> = Vec::with_capacity(nf);
    for _ in 0..nf {
        let s = it.next().ok_or("BOUNDARIES: missing float bits")?;
        float_bits.push(s.parse().map_err(|_| "BOUNDARIES: bad float bits")?);
    }

    let mut out: Vec<String> = Vec::new();
    out.push((ints.len() * 3).to_string());
    for c in &ints {
        out.push((c - 1).to_string());
        out.push(c.to_string());
        out.push((c + 1).to_string());
    }
    out.push((float_bits.len() * 3).to_string());
    for b in &float_bits {
        out.push(b.to_string());
        out.push(nextafter_bits(*b, true).to_string());
        out.push(nextafter_bits(*b, false).to_string());
    }
    Ok(out.join(" "))
}

// ---------------------------------------------------------------------------
// COVER: greedy t-way covering array over domain sizes.
// ---------------------------------------------------------------------------

type TupleKey = (u32, u128); // (dimension mask, packed indices, 16 bits each)

fn pack_tuple(row: &[u32], combo: &[usize]) -> TupleKey {
    let mut mask: u32 = 0;
    let mut code: u128 = 0;
    for (pos, &d) in combo.iter().enumerate() {
        mask |= 1u32 << d;
        code |= (row[d] as u128) << (16 * pos);
    }
    (mask, code)
}

/// Decode counter-th row of a cartesian product (last dimension fastest).
fn odometer_row(counter: u64, sizes: &[u64]) -> Vec<u32> {
    let mut row = vec![0u32; sizes.len()];
    let mut c = counter;
    for i in (0..sizes.len()).rev() {
        let s = sizes[i];
        row[i] = (c % s) as u32;
        c /= s;
    }
    row
}

fn combos(dims: usize, t: usize) -> Vec<Vec<usize>> {
    let mut out = Vec::new();
    for mask in 0u32..(1u32 << dims) {
        if (mask.count_ones() as usize) == t {
            out.push((0..dims).filter(|&d| (mask >> d) & 1 == 1).collect());
        }
    }
    out
}

fn cmd_cover(tokens: &[&str]) -> Result<String, String> {
    if tokens.len() < 4 {
        return Err("COVER: need seed, t and at least one size".to_string());
    }
    let seed: u64 = tokens[1].parse().map_err(|_| "COVER: bad seed")?;
    let t_in: usize = tokens[2].parse().map_err(|_| "COVER: bad t")?;
    let mut sizes: Vec<u64> = Vec::with_capacity(tokens.len() - 3);
    for s in &tokens[3..] {
        sizes.push(s.parse().map_err(|_| "COVER: bad size")?);
    }

    let dims = sizes.len();
    if dims == 0 || sizes.iter().any(|&s| s == 0) {
        return Ok("ROWS 0".to_string());
    }
    if dims > MAX_DIMS || sizes.iter().any(|&s| s > MAX_SIZE) {
        return Ok("TOOLARGE".to_string());
    }
    let t = t_in.max(1).min(dims);
    let combo_list = combos(dims, t);

    // Total t-tuples with overflow/cap checks.
    let mut total_tuples: u64 = 0;
    for combo in &combo_list {
        let mut prod: u64 = 1;
        for &d in combo {
            prod = match prod.checked_mul(sizes[d]) {
                Some(v) => v,
                None => return Ok("TOOLARGE".to_string()),
            };
        }
        total_tuples = match total_tuples.checked_add(prod) {
            Some(v) if v <= MAX_TUPLES => v,
            _ => return Ok("TOOLARGE".to_string()),
        };
    }

    // Seed the uncovered set with every t-tuple.
    let mut uncovered: HashSet<TupleKey> = HashSet::with_capacity(total_tuples as usize);
    for combo in &combo_list {
        let sub_sizes: Vec<u64> = combo.iter().map(|&d| sizes[d]).collect();
        let prod: u64 = sub_sizes.iter().product();
        for counter in 0..prod {
            let sub = odometer_row(counter, &sub_sizes);
            let mut row = vec![0u32; dims];
            for (pos, &d) in combo.iter().enumerate() {
                row[d] = sub[pos];
            }
            uncovered.insert(pack_tuple(&row, combo));
        }
    }

    let tuples_per_row = combo_list.len() as u64;
    let cartesian: u64 = sizes
        .iter()
        .fold(1u64, |acc, &s| acc.saturating_mul(s));
    let enum_mode = cartesian <= ENUM_CARTESIAN_CAP;
    let mut rng = Rng::new(seed);
    let mut rows: Vec<Vec<u32>> = Vec::new();

    while !uncovered.is_empty() {
        let mut best: Option<Vec<u32>> = None;
        let mut best_gain: u64 = 0;
        if enum_mode {
            for counter in 0..cartesian {
                let row = odometer_row(counter, &sizes);
                let gain = combo_list
                    .iter()
                    .filter(|combo| uncovered.contains(&pack_tuple(&row, combo)))
                    .count() as u64;
                if gain > best_gain {
                    best_gain = gain;
                    best = Some(row);
                    if gain == tuples_per_row {
                        break;
                    }
                }
            }
        } else {
            for _ in 0..SAMPLES_PER_ROUND {
                let row: Vec<u32> = sizes.iter().map(|&s| rng.below(s) as u32).collect();
                let gain = combo_list
                    .iter()
                    .filter(|combo| uncovered.contains(&pack_tuple(&row, combo)))
                    .count() as u64;
                if gain > best_gain {
                    best_gain = gain;
                    best = Some(row);
                    if gain == tuples_per_row {
                        break;
                    }
                }
            }
            if best.is_none() {
                // Deterministic fallback: first uncovered tuple in odometer
                // order, embedded in a zero row. Guarantees progress.
                'outer: for combo in &combo_list {
                    let sub_sizes: Vec<u64> = combo.iter().map(|&d| sizes[d]).collect();
                    let prod: u64 = sub_sizes.iter().product();
                    for counter in 0..prod {
                        let sub = odometer_row(counter, &sub_sizes);
                        let mut row = vec![0u32; dims];
                        for (pos, &d) in combo.iter().enumerate() {
                            row[d] = sub[pos];
                        }
                        if uncovered.contains(&pack_tuple(&row, combo)) {
                            best = Some(row);
                            break 'outer;
                        }
                    }
                }
            }
        }
        let best_row = match best {
            Some(r) => r,
            None => break, // unreachable while uncovered is non-empty
        };
        for combo in &combo_list {
            uncovered.remove(&pack_tuple(&best_row, combo));
        }
        rows.push(best_row);
    }

    let mut out = format!("ROWS {}", rows.len());
    for row in &rows {
        out.push('\n');
        for (i, v) in row.iter().enumerate() {
            if i > 0 {
                out.push(' ');
            }
            out.push_str(&v.to_string());
        }
    }
    Ok(out)
}

// ---------------------------------------------------------------------------

fn main() {
    let mut input = String::new();
    if io::stdin().read_to_string(&mut input).is_err() {
        std::process::exit(2);
    }
    let tokens: Vec<&str> = input.split_whitespace().collect();
    if tokens.is_empty() {
        std::process::exit(2);
    }
    let result = match tokens[0] {
        "BOUNDARIES" => cmd_boundaries(&tokens),
        "COVER" => cmd_cover(&tokens),
        _ => Err("unknown command".to_string()),
    };
    match result {
        Ok(out) => println!("{}", out),
        Err(e) => {
            eprintln!("math-hunter: {}", e);
            std::process::exit(2);
        }
    }
}

// ---------------------------------------------------------------------------
// Tests (run in CI via `cargo test`).
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    fn covered_pairs(rows: &[Vec<u32>], dims: usize) -> HashSet<(usize, u32, usize, u32)> {
        let mut set = HashSet::new();
        for row in rows {
            for a in 0..dims {
                for b in (a + 1)..dims {
                    set.insert((a, row[a], b, row[b]));
                }
            }
        }
        set
    }

    fn parse_cover(out: &str) -> Vec<Vec<u32>> {
        let mut lines = out.lines();
        let header = lines.next().unwrap_or("");
        assert!(header.starts_with("ROWS "), "header: {}", header);
        lines
            .filter(|l| !l.trim().is_empty())
            .map(|l| l.split_whitespace().map(|x| x.parse().unwrap()).collect())
            .collect()
    }

    #[test]
    fn nextafter_steps_both_ways() {
        // 1.0 neighbours
        assert_eq!(nextafter_bits(1.0f64.to_bits(), true), 0x3FF0_0000_0000_0001);
        assert_eq!(nextafter_bits(1.0f64.to_bits(), false), 0x3FEF_FFFF_FFFF_FFFF);
        // signed zero -> smallest subnormal of the requested sign
        assert_eq!(nextafter_bits(0.0f64.to_bits(), true), 1);
        assert_eq!(nextafter_bits(0.0f64.to_bits(), false), 0x8000_0000_0000_0001);
        assert_eq!(nextafter_bits((-0.0f64).to_bits(), true), 1);
        assert_eq!(nextafter_bits((-0.0f64).to_bits(), false), 0x8000_0000_0000_0001);
        // negative values: magnitude direction reverses
        assert_eq!(nextafter_bits((-1.0f64).to_bits(), true), 0xBFEF_FFFF_FFFF_FFFF);
        assert_eq!(nextafter_bits((-1.0f64).to_bits(), false), 0xBFF0_0000_0000_0001);
        // extremes
        assert_eq!(nextafter_bits(f64::MAX.to_bits(), true), f64::INFINITY.to_bits());
        assert_eq!(nextafter_bits(f64::MAX.to_bits(), false), 0x7FEF_FFFF_FFFF_FFFE);
        assert_eq!(nextafter_bits(f64::INFINITY.to_bits(), true), f64::INFINITY.to_bits());
        assert_eq!(nextafter_bits(f64::INFINITY.to_bits(), false), f64::MAX.to_bits());
        assert_eq!(nextafter_bits(f64::NEG_INFINITY.to_bits(), false), f64::NEG_INFINITY.to_bits());
        // NaN passes through
        let nan = f64::NAN.to_bits();
        assert_eq!(nextafter_bits(nan, true), nan);
        assert_eq!(nextafter_bits(nan, false), nan);
        // round trip: up then down returns to start (nonzero finite)
        let b = 0.8f64.to_bits();
        assert_eq!(nextafter_bits(nextafter_bits(b, true), false), b);
        assert_eq!(nextafter_bits(nextafter_bits(b, false), true), b);
    }

    #[test]
    fn boundaries_emit_c_minus1_c_c_plus1() {
        let bits = 1.5f64.to_bits();
        let toks: Vec<String> = vec![
            "BOUNDARIES".into(),
            "2".into(),
            "5".into(),
            "-3".into(),
            "1".into(),
            bits.to_string(),
        ];
        let refs: Vec<&str> = toks.iter().map(|s| s.as_str()).collect();
        let out = cmd_boundaries(&refs).unwrap();
        let got: Vec<&str> = out.split_whitespace().collect();
        assert_eq!(got[0], "6");
        assert_eq!(got[1..7].join(","), "4,5,6,-4,-3,-2");
        assert_eq!(got[7], "3");
        assert_eq!(got[8].parse::<u64>().unwrap(), bits);
        assert_eq!(got[9].parse::<u64>().unwrap(), bits + 1);
        assert_eq!(got[10].parse::<u64>().unwrap(), bits - 1);
    }

    #[test]
    fn cover_two_by_two_is_cartesian() {
        let out = cmd_cover(&["COVER", "7", "2", "2", "2"]).unwrap();
        let rows = parse_cover(&out);
        assert_eq!(rows.len(), 4);
        assert_eq!(covered_pairs(&rows, 2).len(), 4);
    }

    #[test]
    fn cover_pairs_complete_for_3x3x3() {
        let out = cmd_cover(&["COVER", "42", "2", "3", "3", "3"]).unwrap();
        let rows = parse_cover(&out);
        let covered = covered_pairs(&rows, 3);
        // 3 dim-pairs x 3 x 3 values = 27 pair-tuples, all must appear.
        assert_eq!(covered.len(), 27);
        assert!(rows.len() <= 12, "rows: {}", rows.len());
    }

    #[test]
    fn cover_triples_complete_small() {
        let out = cmd_cover(&["COVER", "1", "3", "2", "3", "2"]).unwrap();
        let rows = parse_cover(&out);
        // t=3 over 3 dims = full cartesian = 12 rows, all triples covered.
        assert_eq!(rows.len(), 12);
    }

    #[test]
    fn cover_rejects_oversized_domains() {
        // size > 65535 cannot pack into 16 bits
        assert_eq!(cmd_cover(&["COVER", "1", "2", "70000"]).unwrap(), "TOOLARGE");
        // more than 8 dims
        assert_eq!(
            cmd_cover(&["COVER", "1", "2", "2", "2", "2", "2", "2", "2", "2", "2", "2"]).unwrap(),
            "TOOLARGE"
        );
        // tuple count over cap: 6 dims of 100, t=3 -> 20 * 1e6 = 2e7 > 4e6
        assert_eq!(
            cmd_cover(&["COVER", "1", "3", "100", "100", "100", "100", "100", "100"]).unwrap(),
            "TOOLARGE"
        );
    }

    #[test]
    fn cover_is_deterministic_for_seed() {
        let a = cmd_cover(&["COVER", "99", "2", "4", "5", "3", "6"]).unwrap();
        let b = cmd_cover(&["COVER", "99", "2", "4", "5", "3", "6"]).unwrap();
        assert_eq!(a, b);
        let rows = parse_cover(&a);
        assert_eq!(covered_pairs(&rows, 4).len(), 4 * 5 + 4 * 3 + 4 * 6 + 5 * 3 + 5 * 6 + 3 * 6);
    }
}

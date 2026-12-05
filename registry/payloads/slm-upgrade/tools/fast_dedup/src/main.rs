use std::collections::HashSet;
use std::env;
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};

fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf29ce484222325;
    for &b in bytes {
        hash ^= b as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 {
        eprintln!("Usage: fast_dedup <input.jsonl> <output.jsonl>");
        std::process::exit(1);
    }
    let input = File::open(&args[1]).expect("failed to open input");
    let output = File::create(&args[2]).expect("failed to create output");
    let reader = BufReader::new(input);
    let mut writer = BufWriter::new(output);
    let mut seen: HashSet<u64> = HashSet::new();
    let mut kept = 0usize;
    let mut dropped = 0usize;

    for line in reader.lines().map_while(Result::ok) {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let h = fnv1a_64(trimmed.as_bytes());
        if seen.insert(h) {
            writeln!(writer, "{trimmed}").expect("write failed");
            kept += 1;
        } else {
            dropped += 1;
        }
    }
    eprintln!("fast_dedup: kept={kept} dropped={dropped}");
}

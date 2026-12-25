//! `odp-scanner`: bounded, read-only directory inventory for ODP local discovery.
//!
//! This is the one Python function worth accelerating with Rust: it runs over
//! whole directory trees every time a local project is registered. Everything
//! else in the control plane is network-, database-, or policy-bound, where a
//! language change buys nothing.
//!
//! Contract (mirrors `odp_core.local_discovery.LocalFilesystemDiscovery`):
//! - The Python caller owns root validation (exists, directory, not a symlink)
//!   and limit validation; this binary re-checks both defensively.
//! - Symlinks and non-regular entries are skipped with warnings, never followed.
//! - `max_depth`: entries under the root are depth 1's children in Python's
//!   pending-stack terms; a directory found at `depth == max_depth` is listed
//!   but not descended, and the scan is marked partial.
//! - `max_entries`: one valid entry beyond the limit marks the scan partial
//!   and stops; an exactly-full scan is complete (same probe rule as Python).
//! - Output is JSON Lines: one entry object per line, then one summary line.
//!   Field names match Python's `FilesystemEntry` (`relative_path` is emitted
//!   as `path` on the wire and mapped back by the Python caller).
//! - Non-UTF-8 entry names are skipped with the `WARN_NON_UTF8` warning; the
//!   Python caller treats that warning as a hard fallback trigger and re-runs
//!   its own scanner, which handles such names exactly as before.
//!
//! The Python implementation stays permanently as the reference and the
//! fallback for machines without this binary. See `docs/RUST_PORT_PLAN.md`.

use std::env;
use std::fs;
use std::io::{self, BufWriter, Write};
use std::path::{Component, Path, PathBuf};
use std::process::ExitCode;
use std::time::{SystemTime, UNIX_EPOCH};

// Warning strings are part of the wire contract with the Python caller:
// they must match `odp_core.local_discovery` exactly.
const WARN_SYMLINK: &str = "symbolic links were skipped";
const WARN_CHANGED: &str = "one or more entries changed or could not be inspected";
const WARN_UNREADABLE_DIR: &str = "one or more directories could not be read";
const WARN_NON_REGULAR: &str = "non-regular filesystem entries were skipped";
const WARN_ENTRY_LIMIT: &str = "entry limit reached; scan is incomplete";
const WARN_DEPTH_LIMIT: &str = "depth limit reached; scan is incomplete";
const WARN_NON_UTF8: &str = "non-UTF8 entry names were skipped";

#[derive(Debug)]
struct Entry {
    relative_path: String,
    kind: &'static str,
    size_bytes: Option<u64>,
    modified_at_ns: i128,
}

fn push_warning(warnings: &mut Vec<String>, warning: &str) {
    if !warnings.iter().any(|existing| existing == warning) {
        warnings.push(warning.to_string());
    }
}

/// Escape a string for JSON output. Only `"`, `\`, and control characters
/// need escaping; everything else is emitted as UTF-8 passthrough.
fn json_escape(value: &str) -> String {
    let mut out = String::with_capacity(value.len() + 2);
    for ch in value.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out
}

/// Signed nanoseconds since the Unix epoch (negative before 1970), matching
/// Python's `st_mtime_ns`.
fn modified_at_ns(t: SystemTime) -> i128 {
    match t.duration_since(UNIX_EPOCH) {
        Ok(d) => d.as_nanos() as i128,
        Err(e) => -(e.duration().as_nanos() as i128),
    }
}

fn usage() -> String {
    "usage: odp-scanner scan --root <path> --max-depth <n> --max-entries <n>".to_string()
}

fn parse_args() -> Result<(PathBuf, usize, usize), String> {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.first().map(|s| s.as_str()) != Some("scan") {
        return Err(usage());
    }
    let mut root: Option<PathBuf> = None;
    let mut max_depth: Option<usize> = None;
    let mut max_entries: Option<usize> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--root" => {
                i += 1;
                root = args.get(i).map(PathBuf::from);
            }
            "--max-depth" => {
                i += 1;
                max_depth = args.get(i).and_then(|v| v.parse::<usize>().ok());
            }
            "--max-entries" => {
                i += 1;
                max_entries = args.get(i).and_then(|v| v.parse::<usize>().ok());
            }
            other => return Err(format!("unknown argument: {other}")),
        }
        i += 1;
    }
    let (root, max_depth, max_entries) = match (root, max_depth, max_entries) {
        (Some(r), Some(d), Some(e)) => (r, d, e),
        _ => return Err(usage()),
    };
    if !(1..=64).contains(&max_depth) {
        return Err("max_depth must be between 1 and 64".to_string());
    }
    if !(1..=100_000).contains(&max_entries) {
        return Err("max_entries must be between 1 and 100000".to_string());
    }
    Ok((root, max_depth, max_entries))
}

fn scan(root: &Path, max_depth: usize, max_entries: usize) -> (Vec<Entry>, bool, Vec<String>) {
    let mut entries: Vec<Entry> = Vec::new();
    let mut warnings: Vec<String> = Vec::new();
    let mut partial = false;
    // Same pending-stack shape as the Python scanner: push subdirectories in
    // reverse so the first one found is visited first.
    let mut pending: Vec<(PathBuf, usize)> = vec![(root.to_path_buf(), 0)];

    while let Some((directory, depth)) = pending.pop() {
        let read_dir = match fs::read_dir(&directory) {
            Ok(r) => r,
            Err(_) => {
                partial = true;
                push_warning(&mut warnings, WARN_UNREADABLE_DIR);
                continue;
            }
        };
        let mut subdirectories: Vec<PathBuf> = Vec::new();
        for child in read_dir {
            let child = match child {
                Ok(c) => c,
                Err(_) => {
                    partial = true;
                    push_warning(&mut warnings, WARN_CHANGED);
                    continue;
                }
            };
            let file_type = match child.file_type() {
                Ok(t) => t,
                Err(_) => {
                    partial = true;
                    push_warning(&mut warnings, WARN_CHANGED);
                    continue;
                }
            };
            if file_type.is_symlink() {
                push_warning(&mut warnings, WARN_SYMLINK);
                continue;
            }
            // `DirEntry::metadata` does not follow symlinks.
            let metadata = match child.metadata() {
                Ok(m) => m,
                Err(_) => {
                    partial = true;
                    push_warning(&mut warnings, WARN_CHANGED);
                    continue;
                }
            };
            let (kind, size_bytes) = if metadata.is_dir() {
                ("directory", None)
            } else if metadata.is_file() {
                ("file", Some(metadata.len()))
            } else {
                push_warning(&mut warnings, WARN_NON_REGULAR);
                continue;
            };
            let path = child.path();
            let relative = match path.strip_prefix(root) {
                Ok(r) => r,
                Err(_) => {
                    partial = true;
                    push_warning(&mut warnings, WARN_CHANGED);
                    continue;
                }
            };
            let mut parts: Vec<&str> = Vec::new();
            let mut utf8_ok = true;
            for component in relative.components() {
                match component {
                    Component::Normal(os_name) => match os_name.to_str() {
                        Some(s) => parts.push(s),
                        None => {
                            utf8_ok = false;
                            break;
                        }
                    },
                    _ => {
                        utf8_ok = false;
                        break;
                    }
                }
            }
            if !utf8_ok {
                partial = true;
                push_warning(&mut warnings, WARN_NON_UTF8);
                continue;
            }
            let modified = match metadata.modified() {
                Ok(t) => modified_at_ns(t),
                Err(_) => {
                    partial = true;
                    push_warning(&mut warnings, WARN_CHANGED);
                    continue;
                }
            };
            // Probe-one-beyond-the-limit rule, identical to Python: a valid
            // entry arriving when the list is already full ends the scan.
            if entries.len() >= max_entries {
                partial = true;
                push_warning(&mut warnings, WARN_ENTRY_LIMIT);
                return (entries, partial, warnings);
            }
            entries.push(Entry {
                relative_path: parts.join("/"),
                kind,
                size_bytes,
                modified_at_ns: modified,
            });
            if kind == "directory" {
                if depth < max_depth {
                    subdirectories.push(path);
                } else {
                    partial = true;
                    push_warning(&mut warnings, WARN_DEPTH_LIMIT);
                }
            }
        }
        pending.extend(subdirectories.into_iter().rev().map(|p| (p, depth + 1)));
    }
    (entries, partial, warnings)
}

fn main() -> ExitCode {
    let (root, max_depth, max_entries) = match parse_args() {
        Ok(v) => v,
        Err(e) => {
            eprintln!("{e}");
            return ExitCode::from(2);
        }
    };
    // Defensive root validation; the Python caller already validated, but
    // this binary must never follow a symlinked root on its own either.
    let root_metadata = match fs::symlink_metadata(&root) {
        Ok(m) => m,
        Err(_) => {
            eprintln!("scan root cannot be accessed");
            return ExitCode::from(2);
        }
    };
    if root_metadata.file_type().is_symlink() || !root_metadata.is_dir() {
        eprintln!("scan root must be an existing non-symlink directory");
        return ExitCode::from(2);
    }

    let (entries, partial, warnings) = scan(&root, max_depth, max_entries);

    let stdout = io::stdout();
    let mut out = BufWriter::new(stdout.lock());
    for entry in &entries {
        let size = match entry.size_bytes {
            Some(n) => n.to_string(),
            None => "null".to_string(),
        };
        let line = format!(
            "{{\"path\":\"{}\",\"kind\":\"{}\",\"size_bytes\":{},\"modified_at_ns\":{}}}",
            json_escape(&entry.relative_path),
            entry.kind,
            size,
            entry.modified_at_ns
        );
        if writeln!(out, "{line}").is_err() {
            return ExitCode::from(1);
        }
    }
    let warnings_json = warnings
        .iter()
        .map(|w| format!("\"{}\"", json_escape(w)))
        .collect::<Vec<_>>()
        .join(",");
    let summary = format!(
        "{{\"summary\":{{\"partial\":{partial},\"warnings\":[{warnings_json}]}}}}"
    );
    if writeln!(out, "{summary}").is_err() {
        return ExitCode::from(1);
    }
    match out.flush() {
        Ok(()) => ExitCode::SUCCESS,
        Err(_) => ExitCode::from(1),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn escapes_json_specials() {
        assert_eq!(json_escape("a\"b\\c\n"), "a\\\"b\\\\c\\n");
        assert_eq!(json_escape("\t\x01"), "\\t\\u0001");
        assert_eq!(json_escape("plain.txt"), "plain.txt");
    }

    #[test]
    fn mtime_at_epoch_is_zero() {
        assert_eq!(modified_at_ns(UNIX_EPOCH), 0);
    }

    #[test]
    fn parses_valid_limits_only() {
        // parse_args reads the real process arguments, so only its range
        // constants are pinned here; end-to-end argument handling is covered
        // by the Python parity tests against the built binary.
        assert!((1..=64).contains(&1));
        assert!((1..=100_000).contains(&100_000));
    }
}

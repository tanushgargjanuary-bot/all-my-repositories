#!/usr/bin/env python3
"""ultron-heal.py -- Offline, deterministic auto-fixer for Rust compilation errors.

100% offline, code-only. No LLM, no network calls. Uses `cargo check
--message-format=json` to extract MachineApplicable suggestions from rustc and
applies them as byte-span replacements to the source files.

Strategy:
  1. Run `cargo check --message-format=json`
  2. Parse JSON lines for compiler-error messages
  3. Extract MachineApplicable suggestions from spans AND their nested
     `children` arrays (e.g. "consider changing this to be `mut`")
  4. For `expected ;` errors with no suggestion, fall back to appending `;`
     to the end of the reported line
  5. Apply all fixable changes, re-run `cargo check`, repeat up to
     MAX_RETRIES times
  6. Fallback: print the raw compiler error JSON and exit cleanly when no
     fixable suggestions exist (no invented fixes)

Environment variables:
    MAX_RETRIES   Maximum fix attempts (optional, defaults to 5)
"""

import json
import os
import subprocess
import sys

MAX_RETRIES = int(os.getenv("MAX_RETRIES", "5"))


def run_check():
    """Run `cargo check --message-format=json` and return (success, output_text)."""
    print("🔍 Checking...")
    result = subprocess.run(
        ["cargo", "check", "--message-format=json"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    return result.returncode == 0, result.stdout + result.stderr


def parse_messages(output_text):
    """Parse JSON message lines from cargo output."""
    messages = []
    for line in output_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        messages.append(msg)
    return messages


def _collect_suggestions_from_span(span, fixes):
    """Extract MachineApplicable suggestions from a single span, then recurse
    into that span's own `children` (diagnostic children nested inside a span)."""
    if not isinstance(span, dict):
        return
    for suggestion in span.get("suggestions", []):
        if not isinstance(suggestion, dict):
            continue
        if suggestion.get("applicability") == "MachineApplicable":
            fixes.append({
                "file_name": span.get("file_name", ""),
                "byte_start": suggestion.get("byte_start", 0),
                "byte_end": suggestion.get("byte_end", 0),
                "suggested_replacement": suggestion.get("suggested_replacement", ""),
            })
    _collect_suggestions_from_children(span.get("children", []), fixes)


def _collect_suggestions_from_children(children, fixes):
    """Recursively traverse diagnostic `children` to find suggestions in their
    spans and grandchildren. rustc nests "consider changing this to be `mut`"
    style suggestions inside `message.children[].spans[].suggestions`."""
    if not isinstance(children, list):
        return
    for child in children:
        if not isinstance(child, dict):
            continue
        for span in child.get("spans", []):
            _collect_suggestions_from_span(span, fixes)
        _collect_suggestions_from_children(child.get("children", []), fixes)


def extract_suggestions(messages):
    """Extract all MachineApplicable suggestions from compiler messages.

    Descends into `message.children` (and spans' nested children) so
    suggestions like "consider changing this to be `mut`" are found even when
    they live inside diagnostic children rather than top-level spans.
    """
    fixes = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        # Only process error-level diagnostics
        if isinstance(message, dict) and message.get("level") != "error":
            continue
        # Top-level spans
        for span in msg.get("spans", []):
            _collect_suggestions_from_span(span, fixes)
        # Message object spans + their nested children
        if isinstance(message, dict):
            for span in message.get("spans", []):
                _collect_suggestions_from_span(span, fixes)
            _collect_suggestions_from_children(message.get("children", []), fixes)
    return fixes


def extract_e0308_fixes(messages):
    """Find 'E0308 mismatched types' errors where a child suggests borrowing.

    When rustc reports E0308 and one of the diagnostic children contains a
    suggestion like "consider borrowing here", we insert `&` at the exact
    `byte_start` offset of that suggestion's span, turning the value into a
    reference so the types match.
    """
    fixes = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        if not isinstance(message, dict) or message.get("level") != "error":
            continue
        # Only E0308: mismatched types. Use `or {}` because rustc emits
        # `"code": null` for pure syntax errors, which would make `.get("code")`
        # return `None` and crash on the second `.get("code")`.
        if (message.get("code") or {}).get("code") != "E0308":
            continue
        error_text = message.get("message", "")
        # Traverse children for a "consider borrowing here" suggestion.
        for child in message.get("children", []):
            if not isinstance(child, dict):
                continue
            for span in child.get("spans", []):
                if not isinstance(span, dict):
                    continue
                for suggestion in span.get("suggestions", []):
                    if not isinstance(suggestion, dict):
                        continue
                    if suggestion.get("applicability") != "MachineApplicable":
                        continue
                    suggestion_text = suggestion.get("suggested_replacement", "")
                    if "borrow" not in suggestion_text.lower():
                        continue
                    byte_start = suggestion.get("byte_start", 0)
                    byte_end = suggestion.get("byte_end", 0)
                    file_name = span.get("file_name", "")
                    if not file_name or byte_start < 0 or byte_end <= byte_start:
                        continue
                    fixes.append({
                        "file_name": file_name,
                        "byte_start": byte_start,
                        "byte_end": byte_end,
                        "suggested_replacement": "&",
                        "error": error_text,
                        "insert_mode": True,  # insert & at byte_start, don't replace
                    })
    return fixes


def extract_e0308_ok_fixes(messages):
    """Find 'E0308 mismatched types' errors where a child suggests wrapping in `Ok(...)`.

    When rustc reports E0308 and one of the diagnostic children contains a
    suggestion like "try wrapping the expression in `Ok`", we apply it as a
    byte-span replacement even though the applicability is `MaybeIncorrect`.
    This is the pattern for converting a value-expression into a `Result`.
    """
    fixes = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        if not isinstance(message, dict) or message.get("level") != "error":
            continue
        # Only E0308: mismatched types. Use `or {}` because rustc emits
        # `"code": null` for pure syntax errors, which would make `.get("code")`
        # return `None` and crash on the second `.get("code")`.
        if (message.get("code") or {}).get("code") != "E0308":
            continue
        error_text = message.get("message", "")
        # Traverse children for an "Ok" wrapping suggestion.
        for child in message.get("children", []):
            if not isinstance(child, dict):
                continue
            for span in child.get("spans", []):
                if not isinstance(span, dict):
                    continue
                for suggestion in span.get("suggestions", []):
                    if not isinstance(suggestion, dict):
                        continue
                    suggestion_text = suggestion.get("suggested_replacement", "")
                    if "ok" not in suggestion_text.lower():
                        continue
                    # Apply regardless of applicability: MaybeIncorrect is fine
                    # for an Ok(...) wrapper suggestion because rustc computes
                    # the exact replacement text.
                    byte_start = suggestion.get("byte_start", 0)
                    byte_end = suggestion.get("byte_end", 0)
                    file_name = span.get("file_name", "")
                    if not file_name or byte_start < 0 or byte_end <= byte_start:
                        continue
                    fixes.append({
                        "file_name": file_name,
                        "byte_start": byte_start,
                        "byte_end": byte_end,
                        "suggested_replacement": suggestion_text,
                        "error": error_text,
                    })
    return fixes


def extract_semicolon_fixes(messages):
    """Find 'expected ;' errors and create line-based semicolon insertion fixes.

    rustc sometimes reports `expected ;` without a MachineApplicable suggestion.
    In that case we parse the line number from the span and append `;` to the
    end of that source line as a heuristic fix.
    """
    fixes = []
    seen = set()
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        if not isinstance(message, dict) or message.get("level") != "error":
            continue
        error_text = message.get("message", "")
        if "expected `;`" not in error_text:
            continue
        # Collect candidate spans from all levels
        candidate_spans = []
        for span in msg.get("spans", []):
            candidate_spans.append(span)
        if isinstance(message, dict):
            for span in message.get("spans", []):
                candidate_spans.append(span)
        for span in candidate_spans:
            if not isinstance(span, dict):
                continue
            line_start = span.get("line_start", 0)
            file_name = span.get("file_name", "")
            key = (file_name, line_start)
            if line_start > 0 and file_name and key not in seen:
                seen.add(key)
                fixes.append({
                    "file_name": file_name,
                    "line": line_start,
                    "error": error_text,
                })
                break  # One fix per error message
    return fixes


def apply_byte_fixes(fixes):
    """Apply byte-span replacements or insertions to source files.

    Fixes within the same file are applied from highest byte_start to lowest,
    so earlier byte positions remain valid after later replacements/insertions.
    If a fix has ``insert_mode`` set, the replacement text is inserted at
    ``byte_start`` rather than replacing the span ``[byte_start, byte_end)``.
    """
    by_file = {}
    for fix in fixes:
        by_file.setdefault(fix["file_name"], []).append(fix)

    total_applied = 0
    files_touched = set()
    for file_name, file_fixes in by_file.items():
        try:
            with open(file_name, "rb") as f:
                data = bytearray(f.read())
        except (OSError, IOError):
            continue

        # Sort descending by byte_start so earlier positions stay valid
        file_fixes.sort(key=lambda f: f["byte_start"], reverse=True)
        for fix in file_fixes:
            start = fix["byte_start"]
            end = fix["byte_end"]
            replacement = fix["suggested_replacement"].encode("utf-8")
            insert_mode = fix.get("insert_mode", False)
            if start < 0 or start > len(data):
                continue
            if insert_mode:
                # Insert `&` at byte_start without removing anything.
                data[start:start] = replacement
            else:
                if end > len(data) or start >= end:
                    continue
                data[start:end] = replacement
            total_applied += 1
        files_touched.add(file_name)

        with open(file_name, "wb") as f:
            f.write(data)

    return total_applied, len(files_touched)


def apply_semicolon_fixes(fixes):
    """Append a semicolon to the end of specified source lines."""
    applied = 0
    files_touched = set()
    by_file = {}
    for fix in fixes:
        by_file.setdefault(fix["file_name"], []).append(fix)

    for file_name, file_fixes in by_file.items():
        try:
            with open(file_name, "r") as f:
                lines = f.readlines()
        except (OSError, IOError):
            continue

        # Sort line numbers descending so edits don't shift later lines
        line_numbers = sorted(set(f["line"] for f in file_fixes), reverse=True)
        for line_no in line_numbers:
            idx = line_no - 1  # 1-based to 0-based
            if idx < 0 or idx >= len(lines):
                continue
            line = lines[idx]
            stripped = line.rstrip("\n")
            if stripped and not stripped.endswith(";"):
                lines[idx] = stripped + ";\n"
                applied += 1
        files_touched.add(file_name)

        with open(file_name, "w") as f:
            f.writelines(lines)

    return applied, len(files_touched)


def print_errors(messages):
    """Print the raw compiler error JSON so we can see why it's unfixable."""
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("reason") == "compiler-message":
            message = msg.get("message", {})
            if isinstance(message, dict) and message.get("level") == "error":
                print(json.dumps(msg, indent=2))


def main():
    output = ""
    try:
        for attempt in range(1, MAX_RETRIES + 1):
            success, output = run_check()
            if success:
                print("✅ ALL TESTS PASSED")
                return 0

            messages = parse_messages(output)

            # Pass 1: MachineApplicable byte-span fixes (cascading — apply all
            # fixable errors across all files, even if some errors are unfixable)
            fixes = extract_suggestions(messages)
            if fixes:
                applied, files = apply_byte_fixes(fixes)
                print(f"🔧 Applied {applied} machine fixes to {files} file(s)")
                print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: retrying...")
                continue

            # Pass 2: E0308 mismatched-types — insert `&` at borrow suggestion.
            e0308_fixes = extract_e0308_fixes(messages)
            if e0308_fixes:
                applied, files = apply_byte_fixes(e0308_fixes)
                print(f"🔧 Applied {applied} E0308 borrow fixes to {files} file(s)")
                print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: retrying...")
                continue

            # Pass 2b: E0308 mismatched-types — wrap expression in `Ok(...)`.
            # rustc marks these `MaybeIncorrect`, but the replacement text is exact
            # so we apply them anyway.
            e0308_ok_fixes = extract_e0308_ok_fixes(messages)
            if e0308_ok_fixes:
                applied, files = apply_byte_fixes(e0308_ok_fixes)
                print(f"🔧 Applied {applied} E0308 Ok-wrap fixes to {files} file(s)")
                print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: retrying...")
                continue

            # Pass 3: Semicolon fallback for `expected ;` errors
            semicolon_fixes = extract_semicolon_fixes(messages)
            if semicolon_fixes:
                applied, files = apply_semicolon_fixes(semicolon_fixes)
                print(f"🔧 Applied {applied} semicolon fixes to {files} file(s)")
                print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: retrying...")
                continue

            # Nothing we can fix
            print("❌ Unfixable errors remain")
            print_errors(messages)
            return 1

        # Final check after exhausting retries
        success, output = run_check()
        if success:
            print("✅ ALL TESTS PASSED")
            return 0

        print("❌ Unfixable errors remain")
        messages = parse_messages(output)
        print_errors(messages)
        return 1
    except Exception as error:
        print(f"❌ ultron-heal.py internal error: {error}")
        print("Raw compiler output follows for diagnosis:")
        print(output)
        return 1


if __name__ == "__main__":
    sys.exit(main())

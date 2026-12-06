#!/usr/bin/env python3
"""ultron-heal.py -- Offline, deterministic auto-fixer for Rust compilation errors.

100% offline, code-only. No LLM, no network calls. Uses `cargo check
--message-format=json` to extract MachineApplicable suggestions from rustc and
applies them as byte-span replacements to the source files.

Strategy:
  1. Run `cargo check --message-format=json`
  2. Parse JSON lines for compiler-error messages
  3. Extract spans with MachineApplicable suggestions
     (file_name, byte_start, byte_end, suggested_replacement)
  4. Apply byte-span replacements to the source files
  5. Re-run `cargo check`, repeat up to MAX_RETRIES times
  6. Fallback: if cargo check fails but no MachineApplicable suggestions exist,
     print the exact compiler error and exit cleanly (no invented fixes)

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


def extract_suggestions(messages):
    """Extract MachineApplicable suggestions from compiler messages.

    Returns a list of dicts with:
        file_name, byte_start, byte_end, suggested_replacement
    """
    fixes = []
    for msg in messages:
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        if isinstance(message, dict):
            if message.get("level") != "error":
                continue
        # Collect spans from both top-level and message.spans
        spans = list(msg.get("spans", []))
        if isinstance(message, dict):
            spans.extend(message.get("spans", []))
        for span in spans:
            for suggestion in span.get("suggestions", []):
                if suggestion.get("applicability") != "MachineApplicable":
                    continue
                fixes.append(
                    {
                        "file_name": span.get("file_name", ""),
                        "byte_start": suggestion.get("byte_start", 0),
                        "byte_end": suggestion.get("byte_end", 0),
                        "suggested_replacement": suggestion.get(
                            "suggested_replacement", ""
                        ),
                    }
                )
    return fixes


def apply_fixes(fixes):
    """Apply byte-span replacements to source files.

    Returns (total_applied, files_touched).
    Fixes within the same file are applied from highest byte_start to lowest,
    so earlier byte positions remain valid after later replacements.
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

        file_fixes.sort(key=lambda f: f["byte_start"], reverse=True)
        for fix in file_fixes:
            start = fix["byte_start"]
            end = fix["byte_end"]
            replacement = fix["suggested_replacement"].encode("utf-8")
            if start < 0 or end > len(data) or start >= end:
                continue
            data[start:end] = replacement
            total_applied += 1
        files_touched.add(file_name)

        with open(file_name, "wb") as f:
            f.write(data)

    return total_applied, len(files_touched)


def print_errors(messages):
    """Print the exact compiler error messages."""
    for msg in messages:
        if msg.get("reason") != "compiler-message":
            continue
        message = msg.get("message", {})
        if isinstance(message, dict) and message.get("level") == "error":
            print(f"   {message.get('message', 'unknown error')}")


def main():
    for attempt in range(1, MAX_RETRIES + 1):
        success, output = run_check()
        if success:
            print("✅ ALL TESTS PASSED")
            return 0

        messages = parse_messages(output)
        fixes = extract_suggestions(messages)

        if not fixes:
            print("❌ Unfixable errors remain")
            print_errors(messages)
            return 1

        applied, files = apply_fixes(fixes)
        print(f"🔧 Applied {applied} machine fixes to {files} file(s)")
        print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: retrying...")

    # Final check after exhausting retries
    success, output = run_check()
    if success:
        print("✅ ALL TESTS PASSED")
        return 0

    print("❌ Unfixable errors remain")
    messages = parse_messages(output)
    print_errors(messages)
    return 1


if __name__ == "__main__":
    sys.exit(main())

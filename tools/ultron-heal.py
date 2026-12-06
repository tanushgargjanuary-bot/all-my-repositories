#!/usr/bin/env python3
"""ultron-heal.py -- Autonomous self-healing CI/CD loop.

Runs `cargo test --message-format=json`, parses any compiler/test errors,
asks an LLM (via OpenAI-compatible API) for a fix, applies it, and repeats
until all tests pass or the retry limit is reached.

Environment variables:
    OPENAI_API_KEY   API key for the LLM provider (required)
    OPENAI_BASE_URL  Base URL for the LLM API (optional, defaults to OpenAI)
    OPENAI_MODEL     Model name (optional, defaults to gpt-4o)
    MAX_RETRIES      Maximum fix attempts (optional, defaults to 5)
"""

import json
import os
import re
import subprocess
import sys

try:
    from openai import OpenAI
except ImportError:
    print("❌ The `openai` Python package is required. Install it with: pip install openai")
    sys.exit(1)


API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "5"))


def run_tests():
    """Run `cargo test --message-format=json` and return (success, output_text)."""
    print("🔍 Running tests...")
    result = subprocess.run(
        ["cargo", "test", "--message-format=json"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    return result.returncode == 0, result.stdout + result.stderr


def parse_errors(output_text):
    """Extract structured errors from cargo's JSON message format.

    Returns a list of dicts with keys: code, message, file_name, line_start.
    Only cargo compiler errors (not test failures) are extracted here; test
    failures are reported via the non-zero exit code and parsed from text.
    """
    errors = []
    for line in output_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("reason") != "compiler-error":
            continue
        for span in msg.get("spans", []):
            errors.append(
                {
                    "code": (msg.get("code") or {}).get("code", "unknown"),
                    "message": msg.get("message", ""),
                    "file_name": span.get("file_name", "unknown"),
                    "line_start": span.get("line_start", 0),
                    "rendered": msg.get("rendered", ""),
                }
            )
    return errors


def read_file_context(file_name, line_start, context_lines=30):
    """Read a few lines of context around the error line from a source file."""
    try:
        with open(file_name, "r") as f:
            lines = f.readlines()
    except (OSError, IOError):
        return ""
    start = max(0, line_start - context_lines - 1)
    end = min(len(lines), line_start + context_lines)
    snippet = "".join(lines[start:end])
    return snippet


def ask_llm(file_name, line_start, error_code, error_message, rendered, context):
    """Ask the LLM for a fix and return the response text."""
    print(f"🤖 Asking LLM for fix ({error_code} in {file_name}:{line_start})...")
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    prompt = f"""You are a Rust expert fixing a compilation error in the `ultron-core` crate.

ERROR: {error_code}
MESSAGE: {error_message}
FILE: {file_name}:{line_start}

COMPILER OUTPUT:
{rendered}

SOURCE CONTEXT (around the error):
{context}

Instructions:
- Analyze the error and the surrounding source code.
- Produce the complete fixed file content inside a single ```rust code block.
- Do not explain your reasoning outside the code block.
- Only output the code block, nothing else.
"""
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return response.choices[0].message.content or ""


def extract_rust_code_block(response_text):
    """Extract the contents of the first ```rust ... ``` code block."""
    pattern = re.compile(r"```(?:rust)?\n(.*?)\n```", re.DOTALL)
    match = pattern.search(response_text)
    if match:
        return match.group(1)
    # Fallback: try any fenced block
    pattern = re.compile(r"```\n(.*?)\n```", re.DOTALL)
    match = pattern.search(response_text)
    if match:
        return match.group(1)
    return None


def apply_fix(file_name, new_content):
    """Write the fixed content back to the file."""
    print(f"🔄 Applying fix to {file_name}...")
    with open(file_name, "w") as f:
        f.write(new_content)


def main():
    if not API_KEY:
        print("❌ OPENAI_API_KEY environment variable is required")
        sys.exit(1)

    for attempt in range(1, MAX_RETRIES + 1):
        success, output = run_tests()
        if success:
            print("✅ ALL TESTS PASSED")
            return 0

        errors = parse_errors(output)
        if not errors:
            # No compiler errors parseable; maybe test failures. Show a hint and stop.
            print("❌ Tests failed but no parseable compiler errors found.")
            print(output[-2000:] if len(output) > 2000 else output)
            return 1

        # Fix the first error found
        err = errors[0]
        print(
            f"❌ Error found in {err['file_name']}:{err['line_start']} "
            f"[{err['code']}]"
        )

        context = read_file_context(err["file_name"], err["line_start"])
        response = ask_llm(
            err["file_name"],
            err["line_start"],
            err["code"],
            err["message"],
            err.get("rendered", ""),
            context,
        )

        new_content = extract_rust_code_block(response)
        if new_content is None:
            print("❌ LLM did not return a usable code block.")
            print(response[-1000:] if len(response) > 1000 else response)
            return 1

        apply_fix(err["file_name"], new_content)
        print(f"🔄 Attempt {attempt}/{MAX_RETRIES}: fix applied, retrying...")

    # Final check
    success, output = run_tests()
    if success:
        print("✅ ALL TESTS PASSED")
        return 0

    print("❌ MAX RETRIES REACHED — tests still failing")
    return 1


if __name__ == "__main__":
    sys.exit(main())

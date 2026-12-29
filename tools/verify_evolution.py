#!/usr/bin/env python3
"""verify_evolution.py -- Evolution Substrate gatekeeper (Phase 4).

Simulates the Evolution Substrate: any proposed code change to the Ultron
codebase must be accompanied by a valid Lean 4 proof file proving the change
preserves the formal safety invariants in `lean/CedarModel.lean`.

Usage:
    python3 tools/verify_evolution.py <proposed_change_path> [--lean-bin lean]

Behavior:
  1. Resolves the proposed change path.
  2. Looks for a corresponding Lean 4 proof file (same stem, `.lean` extension)
     in the `lean/` directory.
  3. If no proof file exists -> REJECT.
  4. If a proof file exists but `lean` reports errors -> REJECT.
  5. If the proof checks cleanly -> ALLOW (print the change path).

Exit codes:
  0  Change allowed.
  1  Change rejected (missing or invalid proof).
  2  Internal error (bad arguments, cannot run lean, etc.).
"""

import argparse
import os
import subprocess
import sys

LEAN_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lean")


def proof_path_for(change_path: str) -> str:
    """Return the expected Lean 4 proof path for a proposed change.

    A change at `crates/foo/bar.rs` expects a proof at `lean/bar.lean`.
    """
    stem = os.path.splitext(os.path.basename(change_path))[0]
    return os.path.join(LEAN_DIR, f"{stem}.lean")


def run_lean(lean_bin: str, proof_file: str) -> tuple[bool, str]:
    """Run `lean` on the proof file.

    Returns (ok, output). If `lean` is not installed, we treat the proof as
    invalid (cannot verify -> reject).
    """
    try:
        result = subprocess.run(
            [lean_bin, proof_file],
            capture_output=True,
            text=True,
            timeout=120,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except FileNotFoundError:
        return False, f"lean binary '{lean_bin}' not found; cannot verify proof"
    except subprocess.TimeoutExpired:
        return False, f"lean timed out checking {proof_file}"


def verify(change_path: str, lean_bin: str = "lean") -> int:
    """Verify a proposed code change. Returns exit code."""
    if not os.path.isfile(change_path):
        print(f"❌ proposed change not found: {change_path}", file=sys.stderr)
        return 2

    proof_file = proof_path_for(change_path)

    # Step 1: proof file must exist.
    if not os.path.isfile(proof_file):
        print(f"❌ REJECT: no Lean 4 proof file for {change_path}")
        print(f"   expected at: {proof_file}")
        return 1

    # Step 2: proof must check cleanly under `lean`.
    ok, output = run_lean(lean_bin, proof_file)
    if not ok:
        print(f"❌ REJECT: Lean 4 proof failed for {change_path}")
        print(f"   proof file: {proof_file}")
        print("   lean output:")
        for line in output.splitlines():
            print(f"     {line}")
        return 1

    # Step 3: proof is valid -> allow.
    print(f"✅ ALLOW: {change_path} (proof verified at {proof_file})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evolution Substrate gatekeeper: verify a code change has a valid Lean 4 proof."
    )
    parser.add_argument(
        "change",
        help="Path to the proposed code change file.",
    )
    parser.add_argument(
        "--lean-bin",
        default="lean",
        help="Path to the Lean 4 executable (default: lean).",
    )
    args = parser.parse_args()

    return verify(args.change, args.lean_bin)


if __name__ == "__main__":
    sys.exit(main())

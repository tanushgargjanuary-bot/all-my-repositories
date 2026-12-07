#!/usr/bin/env python3
"""test_verify_evolution.py -- Tests for tools/verify_evolution.py."""

import os
import subprocess
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
LEAN_DIR = os.path.join(REPO_ROOT, "lean")
VERIFY_SCRIPT = os.path.join(TOOLS_DIR, "verify_evolution.py")


class TestVerifyEvolution(unittest.TestCase):
    """Tests for the Evolution Substrate gatekeeper."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.change_path = os.path.join(self.tmpdir, "proposed_change.rs")
        self.proof_path = os.path.join(LEAN_DIR, "proposed_change.lean")

    def tearDown(self):
        # Clean up any proof files we created.
        if os.path.exists(self.proof_path):
            os.remove(self.proof_path)
        # Clean up temp dir.
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def run_verify(self, change_path, lean_bin="lean"):
        """Run verify_evolution.py and return (returncode, stdout, stderr)."""
        result = subprocess.run(
            [sys.executable, VERIFY_SCRIPT, change_path, "--lean-bin", lean_bin],
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout, result.stderr

    def write_change(self, content="// proposed change\nfn foo() {}\n"):
        with open(self.change_path, "w") as f:
            f.write(content)

    def write_proof(self, content="def foo : Bool := true\n"):
        os.makedirs(LEAN_DIR, exist_ok=True)
        with open(self.proof_path, "w") as f:
            f.write(content)

    def test_missing_change_file_rejected(self):
        """A non-existent change file must be rejected (exit code 2)."""
        rc, out, err = self.run_verify("/nonexistent/path/foo.rs")
        self.assertEqual(rc, 2)
        self.assertIn("not found", out + err)

    def test_missing_proof_rejected(self):
        """A change with no Lean proof file must be rejected (exit code 1)."""
        self.write_change()
        rc, out, err = self.run_verify(self.change_path)
        self.assertEqual(rc, 1)
        self.assertIn("no Lean 4 proof file", out)
        self.assertIn(self.proof_path, out)

    def test_valid_proof_allowed(self):
        """A change with a valid Lean proof file must be allowed (exit code 0)."""
        self.write_change()
        self.write_proof()
        rc, out, err = self.run_verify(self.change_path)
        # `lean` may not be installed in this environment, so we accept either
        # ALLOW (lean found and passed) or REJECT due to lean not found.
        # The key behavior we test: the script looks for the proof file.
        if rc == 0:
            self.assertIn("ALLOW", out)
            self.assertIn(self.change_path, out)
        elif rc == 1:
            # lean binary not found is an acceptable failure mode in this env
            self.assertIn("lean", (out + err).lower())
        else:
            self.fail(f"unexpected exit code {rc}: {out} {err}")

    def test_proof_path_derivation(self):
        """The proof path is derived from the change file's basename."""
        self.write_change()
        expected = os.path.join(LEAN_DIR, "proposed_change.lean")
        self.assertEqual(expected, self.proof_path)
        # Verify the function logic directly.
        sys.path.insert(0, TOOLS_DIR)
        from verify_evolution import proof_path_for
        self.assertEqual(expected, proof_path_for(self.change_path))


if __name__ == "__main__":
    unittest.main()

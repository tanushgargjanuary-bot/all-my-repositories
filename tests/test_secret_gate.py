"""Tests for the committed-secret gate and its high-confidence pattern split."""

import pathlib
import subprocess
import sys
import tempfile
import unittest

from odp_core.redaction import HIGH_CONFIDENCE_LABELS, redact

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "check_secrets.py"


class HighConfidenceSplitTests(unittest.TestCase):
    def test_generic_assignment_is_not_high_confidence(self):
        # It matches ordinary code such as ``token = os.environ.get(...)``.
        self.assertNotIn("generic-assignment", HIGH_CONFIDENCE_LABELS)

    def test_token_formats_are_high_confidence(self):
        for label in ("aws-access-key-id", "github-token", "private-key-block",
                      "url-credentials", "jwt"):
            self.assertIn(label, HIGH_CONFIDENCE_LABELS)

    def test_high_confidence_labels_actually_fire(self):
        _, labels = redact("postgres://alice:password123@db.internal/app")
        self.assertIn("url-credentials", labels)


class SecretGateScriptTests(unittest.TestCase):
    def _run(self, *paths):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, paths)],
                              capture_output=True, text=True)

    def test_passes_on_benign_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "benign.txt"
            target.write_text("token = os.environ.get('TOKEN')\n", encoding="utf-8")
            result = self._run(target)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_fails_on_known_token_format_without_echoing_the_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "leak.txt"
            secret = "AKIA" + "Q" * 16
            target.write_text(f"aws={secret}\n", encoding="utf-8")
            result = self._run(target)
        self.assertEqual(result.returncode, 1)
        self.assertIn("aws-access-key-id", result.stdout)
        # The gate reports the label, never the credential itself.
        self.assertNotIn(secret, result.stdout)

    def test_repository_is_currently_clean(self):
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

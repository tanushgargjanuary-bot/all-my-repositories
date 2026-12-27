"""Tests for tools/flake_score.py (fractal batch D4).

The classification table is the contract: insufficient (<5 runs), stable,
broken, changed (exactly one transition), flaky (>=2), quarantine (>=3).
Each verdict gets an exact-history test.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    path = ROOT / "tools" / "flake_score.py"
    spec = importlib.util.spec_from_file_location("flake_score", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["flake_score"] = module
    spec.loader.exec_module(module)
    return module


fs = _load()


class FlakeScoreTests(unittest.TestCase):
    def test_insufficient_history(self) -> None:
        score = fs.score_history("c", [True, True])
        self.assertEqual(score.verdict, "insufficient")
        self.assertFalse(score.quarantine)

    def test_stable_and_broken(self) -> None:
        self.assertEqual(fs.score_history("c", [True] * 6).verdict, "stable")
        self.assertEqual(fs.score_history("c", [False] * 6).verdict, "broken")

    def test_single_transition_is_changed_not_flaky(self) -> None:
        score = fs.score_history("c", [True, True, True, False, False, False])
        self.assertEqual(score.verdict, "changed")
        self.assertEqual(score.transitions, 1)
        self.assertFalse(score.quarantine)

    def test_flaky_quarantine_threshold(self) -> None:
        watch = fs.score_history("c", [True, False, True, True, True, True])
        self.assertEqual(watch.verdict, "flaky")
        self.assertFalse(watch.quarantine)
        hot = fs.score_history("c", [True, False, True, False, True, False])
        self.assertEqual(hot.verdict, "flaky")
        self.assertTrue(hot.quarantine)

    def test_parse_shapes_and_errors(self) -> None:
        self.assertEqual(fs.parse_history({"a": [True]}), {"a": [True]})
        self.assertEqual(
            fs.parse_history([{"name": "a", "outcomes": [False]}]), {"a": [False]})
        with self.assertRaises(ValueError):
            fs.parse_history({"a": [1, 0]})
        with self.assertRaises(ValueError):
            fs.parse_history([{"name": "a"}])
        with self.assertRaises(ValueError):
            fs.parse_history("nope")

    def test_cli_exit_codes(self) -> None:
        tool = ROOT / "tools" / "flake_score.py"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hist.json"
            path.write_text(json.dumps({"ok": [True] * 6}), encoding="utf-8")
            clean = subprocess.run([sys.executable, str(tool), str(path)],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            path.write_text(json.dumps(
                {"hot": [True, False, True, False, True, False]}), encoding="utf-8")
            hot = subprocess.run([sys.executable, str(tool), str(path), "--format", "json"],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(hot.returncode, 1)
            self.assertEqual(json.loads(hot.stdout)["quarantine"], ["hot"])
            bad = subprocess.run([sys.executable, str(tool), str(Path(tmp) / "missing.json")],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()

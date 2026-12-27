"""Tests for tools/scan_diff.py (fractal batch D5).

Covers: identity conventions (provider:name, path fallback), fingerprint
stability under JSON key reordering, added/removed/changed classification,
duplicate identities, wrapper-object scans, and CLI exit codes.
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
    path = ROOT / "tools" / "scan_diff.py"
    spec = importlib.util.spec_from_file_location("scan_diff", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["scan_diff"] = module
    spec.loader.exec_module(module)
    return module


sd = _load()

ENTRY_A = {"provider_id": "ollama", "name": "llama3", "size_bytes": 100}
ENTRY_B = {"provider_id": "lmstudio", "name": "qwen", "size_bytes": 200}


class ScanDiffTests(unittest.TestCase):
    def test_identical_scans_not_invalidated(self) -> None:
        old = sd.normalise_scan([ENTRY_A, ENTRY_B])
        new = sd.normalise_scan([dict(ENTRY_B), dict(ENTRY_A)])
        diff = sd.diff_scans(old, new)
        self.assertFalse(diff.invalidated)
        self.assertEqual(diff.unchanged, 2)
        self.assertEqual(diff.old_fingerprint, diff.new_fingerprint)

    def test_key_order_cannot_fake_change(self) -> None:
        reordered = {"size_bytes": 100, "name": "llama3", "provider_id": "ollama"}
        self.assertEqual(sd.entry_fingerprint(ENTRY_A), sd.entry_fingerprint(reordered))

    def test_added_removed_changed(self) -> None:
        changed_a = dict(ENTRY_A, size_bytes=101)
        entry_c = {"path": "/models/x.gguf", "size_bytes": 5}
        old = sd.normalise_scan([ENTRY_A, ENTRY_B])
        new = sd.normalise_scan([changed_a, entry_c])
        diff = sd.diff_scans(old, new)
        self.assertTrue(diff.invalidated)
        self.assertEqual(diff.added, ("/models/x.gguf",))
        self.assertEqual(diff.removed, ("lmstudio:qwen",))
        self.assertEqual([c[0] for c in diff.changed], ["ollama:llama3"])
        self.assertEqual(diff.unchanged, 0)

    def test_wrapper_object_and_duplicates(self) -> None:
        wrapped = sd.normalise_scan({"models": [ENTRY_A, dict(ENTRY_A)]})
        self.assertEqual(sorted(wrapped), ["ollama:llama3", "ollama:llama3#2"])
        with self.assertRaises(ValueError):
            sd.normalise_scan({"unexpected": []})
        with self.assertRaises(ValueError):
            sd.normalise_scan([42])

    def test_cli_exit_codes(self) -> None:
        tool = ROOT / "tools" / "scan_diff.py"
        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            old_path.write_text(json.dumps([ENTRY_A]), encoding="utf-8")
            new_path.write_text(json.dumps([ENTRY_A]), encoding="utf-8")
            same = subprocess.run([sys.executable, str(tool), str(old_path), str(new_path)],
                                  capture_output=True, text=True, check=False)
            self.assertEqual(same.returncode, 0, same.stderr)
            new_path.write_text(json.dumps([ENTRY_B]), encoding="utf-8")
            differ = subprocess.run(
                [sys.executable, str(tool), str(old_path), str(new_path), "--format", "json"],
                capture_output=True, text=True, check=False)
            self.assertEqual(differ.returncode, 1)
            payload = json.loads(differ.stdout)
            self.assertTrue(payload["invalidated"])
            self.assertEqual(payload["added"], ["lmstudio:qwen"])


if __name__ == "__main__":
    unittest.main()

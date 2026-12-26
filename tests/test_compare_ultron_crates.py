"""The owner-run ultron-vs-Ultron-Jarvis crate diff tool must classify files correctly."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "compare_ultron_crates",
    Path(__file__).resolve().parents[1] / "tools" / "compare_ultron_crates.py",
)
assert _SPEC is not None and _SPEC.loader is not None
MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(MODULE)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class CompareCratesTests(unittest.TestCase):
    def test_classifies_identical_different_and_only_in_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            left, right = base / "ultron", base / "jarvis"
            _write(left, "crates/core/same.rs", "same")
            _write(right, "crates/core/same.rs", "same")
            _write(left, "crates/core/diff.rs", "v1")
            _write(right, "crates/core/diff.rs", "v2")
            _write(left, "crates/ipc/only_left.rs", "x")
            _write(right, "crates/ipc/only_right.rs", "y")
            areas = MODULE.compare(left, right)
            self.assertEqual(areas["core"], {"identical": 1, "different": 1, "only_ultron": 0, "only_jarvis": 0})
            self.assertEqual(areas["ipc"]["only_ultron"], 1)
            self.assertEqual(areas["ipc"]["only_jarvis"], 1)

    def test_missing_paths_return_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope"
            self.assertEqual(MODULE.main([str(missing), str(missing)]), 2)

    def test_identical_trees_report_no_differences(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for side in ("a", "b"):
                _write(base / side, "crates/core/lib.rs", "code")
            areas = MODULE.compare(base / "a", base / "b")
            self.assertEqual(areas["core"]["different"], 0)
            self.assertEqual(areas["core"]["identical"], 1)


if __name__ == "__main__":
    unittest.main()

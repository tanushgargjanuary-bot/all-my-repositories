"""Tests for tools/invariant_map.py (fractal batch D3).

Synthetic Lean/test corpora pin the mapping rule; the real-repo test asserts
the current Lean theorems are all referenced by the Python mirror tests, so
an unmapped invariant fails loudly instead of drifting silently.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    path = ROOT / "tools" / "invariant_map.py"
    spec = importlib.util.spec_from_file_location("invariant_map", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["invariant_map"] = module
    spec.loader.exec_module(module)
    return module


im = _load()


class InvariantMapTests(unittest.TestCase):
    def test_extract_theorems_in_order_deduped(self) -> None:
        lean = ("theorem alpha_ok : True := trivial\n"
                "lemma beta_ok : True := trivial\n"
                "theorem alpha_ok : True := trivial\n"
                "-- theorem commented_out : True\n")
        self.assertEqual(im.extract_theorems(lean), ["alpha_ok", "beta_ok"])

    def test_unmapped_reported_sorted(self) -> None:
        corpus = "def test_alpha_ok(self): ..."
        self.assertEqual(im.find_unmapped(["alpha_ok", "zeta_missing"], corpus),
                         ["zeta_missing"])

    def test_empty_lean_source_refuses_vacuous_pass(self) -> None:
        tool = ROOT / "tools" / "invariant_map.py"
        with tempfile.TemporaryDirectory() as tmp:
            lean_path = Path(tmp) / "Empty.lean"
            lean_path.write_text("-- no theorems here\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(tool), "--lean", str(lean_path)],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn("vacuous", result.stderr)

    def test_real_lean_theorems_all_mapped(self) -> None:
        lean_text = (ROOT / "lean" / "CedarModel.lean").read_text(encoding="utf-8")
        theorems = im.extract_theorems(lean_text)
        self.assertTrue(theorems, "expected at least one Lean theorem")
        corpus, count = im.collect_corpus(
            [ROOT / "tests", ROOT / "python/ultron_workers/tests"])
        self.assertGreater(count, 0)
        self.assertEqual(im.find_unmapped(theorems, corpus), [])


if __name__ == "__main__":
    unittest.main()

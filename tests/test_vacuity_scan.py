"""Tests for tools/vacuity_scan.py (fractal batch D2).

Synthetic sources cover: real assertions (assert, self.assert*, raises),
tautologies, the no-assertion path, nested-def exclusion, the allow marker,
and unparseable input. Each synthetic case is chosen so the expected finding
set is exact, not approximate.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    path = ROOT / "tools" / "vacuity_scan.py"
    spec = importlib.util.spec_from_file_location("vacuity_scan", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["vacuity_scan"] = module
    spec.loader.exec_module(module)
    return module


vs = _load()


def _kinds(text: str) -> list[tuple[str, str]]:
    return [(f.kind, f.test_name) for f in vs.scan_source(text, "synthetic.py")]


class VacuityScanTests(unittest.TestCase):
    def test_real_assertion_is_clean(self) -> None:
        src = "def test_x():\n    assert 1 + 1 == 2\n"
        self.assertEqual(_kinds(src), [])

    def test_self_assert_methods_count(self) -> None:
        src = ("class T:\n"
               "    def test_y(self):\n"
               "        self.assertEqual(2, 2)\n"
               "        self.assertTrue(all([]) == [])\n")
        self.assertEqual(_kinds(src), [])

    def test_underscore_assert_helpers_count(self) -> None:
        src = ("class T:\n"
               "    def test_random(self):\n"
               "        self._assert_invariants(result, executor)\n")
        self.assertEqual(_kinds(src), [])

    def test_raises_guard_counts(self) -> None:
        src = ("def test_z():\n"
               "    with pytest.raises(ValueError):\n"
               "        int('nope')\n")
        self.assertEqual(_kinds(src), [])

    def test_no_assertion_flagged(self) -> None:
        src = "def test_w():\n    print('hello')\n"
        self.assertEqual(_kinds(src), [("no-assertion", "test_w")])

    def test_tautologies_flagged(self) -> None:
        src = ("def test_a():\n    assert True\n"
               "def test_b():\n    x = 1\n    assert x == x\n"
               "def test_c():\n    assert 1 == 1\n")
        kinds = _kinds(src)
        self.assertEqual([k for k, _ in kinds].count("tautology"), 3)
        self.assertEqual([k for k, _ in kinds].count("no-assertion"), 3)

    def test_assertion_in_loop_counts(self) -> None:
        src = ("def test_loop():\n"
               "    for i in range(3):\n"
               "        assert i >= 0\n")
        self.assertEqual(_kinds(src), [])

    def test_nested_def_assertion_does_not_count(self) -> None:
        src = ("def test_outer():\n"
               "    def helper():\n"
               "        assert True is True\n"
               "    helper()\n")
        self.assertEqual(_kinds(src), [("no-assertion", "test_outer")])

    def test_allow_marker_suppresses(self) -> None:
        src = ("# vacuity: allow - exercises import side effect only\n"
               "def test_smoke():\n"
               "    import thing  # noqa\n")
        self.assertEqual(_kinds(src), [])

    def test_unparseable_reported(self) -> None:
        findings = vs.scan_source("def test_broken(:\n", "bad.py")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].kind, "unparseable")

    def test_non_test_functions_ignored(self) -> None:
        src = "def helper():\n    pass\n"
        self.assertEqual(_kinds(src), [])


if __name__ == "__main__":
    unittest.main()

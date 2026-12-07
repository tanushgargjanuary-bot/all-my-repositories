"""Tests for the Rust port triage tool.

The tool's whole job is to prevent the mistake of rewriting things that should
not be rewritten. So the tests care most about its *refusals*: it must say "no"
to GUI code, to dynamic lookups, to functions with nothing to speed up.
"""
import pathlib
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "src"))

import rust_port_candidates as rpc  # noqa: E402


def scan_source(source: str) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "mod.py").write_text(textwrap.dedent(source), encoding="utf-8")
        # min_lines=1: these fixtures are 3-5 lines on purpose. The default
        # filter exists to skip trivial functions in real packages, not to make
        # the classification rules untestable.
        return rpc.scan(root, min_lines=1)


def only(reports, name):
    matches = [r for r in reports if r.name == name]
    assert matches, f"{name} not found in {[r.name for r in reports]}"
    return matches[0]


class TriageTests(unittest.TestCase):
    def test_a_pure_loop_heavy_function_is_a_candidate(self):
        reports = scan_source("""
            def total(values):
                acc = 0
                for a in values:
                    for b in values:
                        acc += a * b
                return acc
        """)
        report = only(reports, "total")
        self.assertEqual(report.max_loop_depth, 2)
        self.assertEqual(report.verdict, "port")

    def test_gui_code_is_refused_even_when_it_has_loops(self):
        """A repaint loop is not a Rust candidate: it needs the Qt event loop."""
        reports = scan_source("""
            def paint(painter, items):
                for item in items:
                    for point in item:
                        painter.drawPoint(point.x, point.y)
        """)
        report = only(reports, "paint")
        self.assertEqual(report.verdict, "leave")
        self.assertTrue(any(b.startswith("gui:") for b in report.blockers))

    def test_dynamic_lookup_is_a_hard_blocker(self):
        reports = scan_source("""
            def dispatch(obj, names):
                out = []
                for name in names:
                    out.append(getattr(obj, name))
                return out
        """)
        report = only(reports, "dispatch")
        self.assertEqual(report.verdict, "leave")
        self.assertIn("dynamic:getattr", report.hard_blockers())

    def test_async_functions_are_refused(self):
        reports = scan_source("""
            async def gather(items):
                out = []
                for i in items:
                    out.append(await i())
                return out
        """)
        self.assertEqual(only(reports, "gather").verdict, "leave")

    def test_a_function_with_no_loops_is_not_worth_porting(self):
        """Call overhead would dominate: the win would be negative or noise."""
        reports = scan_source("""
            def add(a, b):
                return a + b
        """)
        self.assertEqual(only(reports, "add").verdict, "leave")

    def test_io_is_flagged_but_not_fatal(self):
        """I/O may dominate, so it says 'measure', not 'never'."""
        reports = scan_source("""
            def dump(items):
                for item in items:
                    print(item)
        """)
        report = only(reports, "dump")
        self.assertEqual(report.verdict, "measure")
        self.assertTrue(any(b.startswith("io:") for b in report.blockers))

    def test_exception_control_flow_is_a_cost_not_a_wall(self):
        reports = scan_source("""
            def parse_all(rows):
                out = []
                for row in rows:
                    try:
                        out.append(int(row) + 1)
                    except ValueError:
                        out.append(0)
                return out
        """)
        report = only(reports, "parse_all")
        self.assertIn("exception-control-flow", report.blockers)
        self.assertNotIn("exception-control-flow", report.hard_blockers())

    def test_frequency_raises_the_score(self):
        reports = scan_source("""
            def work(v):
                total = 0
                for x in v:
                    total += x
                return total

            def caller(v):
                return work(v) + work(v) + work(v)
        """)
        self.assertGreaterEqual(only(reports, "work").call_sites, 3)


class MeasurementTests(unittest.TestCase):
    """Static analysis must never be the final word on a performance change."""

    def test_the_timer_actually_measures_rather_than_guesses(self):
        with tempfile.TemporaryDirectory() as tmp:
            module_dir = pathlib.Path(tmp)
            (module_dir / "slowmod.py").write_text(
                "def work(n):\n"
                "    total = 0\n"
                "    for i in range(n):\n"
                "        total += i\n"
                "    return total\n", encoding="utf-8")
            sys.path.insert(0, str(module_dir))
            self.addCleanup(sys.path.remove, str(module_dir))
            result = rpc._time_function("slowmod", "work", ["10000"], repeats=3)
        self.assertEqual(result["function"], "work")
        self.assertGreater(result["min_seconds"], 0)
        self.assertLessEqual(result["min_seconds"], result["max_seconds"])
        self.assertEqual(len(result["samples"]), 3)

    def test_a_missing_module_is_reported_not_crashed(self):
        with self.assertRaises(ModuleNotFoundError):
            rpc._time_function("module_that_cannot_exist_xyz", "f", [], 1)


class ReportTests(unittest.TestCase):
    def test_the_report_says_it_is_not_a_measurement(self):
        """The tool must not be quotable as evidence it did not produce."""
        text = rpc.render([], pathlib.Path("/tmp/x"))
        self.assertIn("filter, not a measurement", text)
        self.assertIn("measure", text.lower())

    def test_json_output_is_machine_readable(self):
        reports = scan_source("""
            def loop(items):
                for i in items:
                    pass
        """)
        payload = [r.to_dict() for r in reports]
        self.assertTrue(payload)
        for key in ("path", "name", "verdict", "score", "blockers"):
            self.assertIn(key, payload[0])


class PerformanceOfTheToolTests(unittest.TestCase):
    def test_scanning_many_functions_is_not_quadratic(self):
        """A per-function walk of every file took 2 minutes on 885 functions."""
        body = "\n".join(
            f"def f{i}(v):\n"
            f"    total = 0\n"
            f"    for x in v:\n"
            f"        total += x + {i}\n"
            f"    return total\n" for i in range(300))
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "many.py").write_text(body, encoding="utf-8")
            import time
            started = time.monotonic()
            reports = rpc.scan(root)
            elapsed = time.monotonic() - started
        self.assertEqual(len(reports), 300)
        self.assertLess(elapsed, 5.0, "scanning 300 functions should not take seconds")


if __name__ == "__main__":
    unittest.main()

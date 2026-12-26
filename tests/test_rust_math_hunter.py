"""Contract tests for the optional Rust math-hunter engine.

The Rust helper (`crates/math-hunter`) accelerates only the two pure
combinatorial kernels of `tools/math_bug_hunter.py` (boundary neighbours
and t-way covering arrays); Python recounts all coverage itself. These
tests pin:

- fallback behaviour when the engine is absent, too-small-domain, or
  broken (a broken engine disables itself instead of stealing timeouts);
- exact BOUNDARIES parity with the Python reference (bit-for-bit,
  including signed zeros), whenever the binary has been built — skipped
  loudly, with the build command, when it has not (mirrors
  test_rust_scanner.py).

CI builds the crate and runs the parity tests for real.
"""

import importlib.util
import math
import os
import random
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HUNTER_PATH = ROOT / "tools" / "math_bug_hunter.py"


def _load_hunter():
    spec = importlib.util.spec_from_file_location("math_bug_hunter", HUNTER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["math_bug_hunter"] = module
    spec.loader.exec_module(module)
    return module


H = _load_hunter()

BINARY_CANDIDATES = [
    os.environ.get("MATH_HUNTER_BIN"),
    ROOT / "crates" / "math-hunter" / "target" / "release" / "math-hunter",
    ROOT / "crates" / "math-hunter" / "target" / "debug" / "math-hunter",
    ROOT / "target" / "release" / "math-hunter",
]
MATH_HUNTER_BIN = next(
    (str(p) for p in BINARY_CANDIDATES if p and Path(p).is_file()), None)


def _bits(f):
    return struct.unpack("<Q", struct.pack("<d", f))[0]


def _from_bits(b):
    return struct.unpack("<d", struct.pack("<Q", b))[0]


class EngineFallbackLogicTests(unittest.TestCase):
    """Run everywhere: failure handling must never break the fallback."""

    def setUp(self):
        self._old_disabled = H._RUST_STATE["disabled"]
        H._RUST_STATE["disabled"] = False
        self.addCleanup(lambda: H._RUST_STATE.__setitem__("disabled", self._old_disabled))

    def test_toolarge_falls_back_to_pairwise_without_disabling(self):
        dims = [[0, 1, 2], [10, 20], [True, False]]
        with mock.patch.object(H, "_RUST_BIN", "fake-engine"), \
                mock.patch.object(H, "_rust_cover",
                                  side_effect=RuntimeError("domain too large for engine")):
            rows, covered, total, t_used = H.cover(dims, random.Random(5))
        self.assertEqual((covered, total, t_used), (16, 16, 2))
        self.assertFalse(H._RUST_STATE["disabled"],
                         "TOOLARGE is a legitimate answer, not a broken engine")

    def test_broken_engine_disables_itself(self):
        dims = [[0, 1, 2], [10, 20], [True, False]]
        with mock.patch.object(H, "_RUST_BIN", "fake-engine"), \
                mock.patch.object(H, "_rust_cover",
                                  side_effect=RuntimeError("engine timed out")):
            rows, covered, total, t_used = H.cover(dims, random.Random(5))
        self.assertEqual((covered, total), (16, 16))
        self.assertTrue(H._RUST_STATE["disabled"],
                        "a failing engine must be disabled for the rest of the run")

    def test_boundary_engine_failure_falls_back(self):
        with mock.patch.object(H, "_RUST_BIN", "fake-engine"), \
                mock.patch.object(H, "_rust_boundaries",
                                  side_effect=RuntimeError("engine exploded")):
            pool = H.boundary_pool([5, 0.8])
        self.assertTrue(H._RUST_STATE["disabled"])
        self.assertEqual({4, 5, 6} - set(pool), set())
        self.assertIn(math.nextafter(0.8, math.inf), pool)
        self.assertIn(math.nextafter(0.8, -math.inf), pool)


@unittest.skipUnless(
    MATH_HUNTER_BIN,
    "math-hunter binary not built; build with: "
    "cargo build --release --manifest-path crates/math-hunter/Cargo.toml")
class RustParityTests(unittest.TestCase):
    """Run in CI against the built binary."""

    def setUp(self):
        patcher = mock.patch.object(H, "_RUST_BIN", MATH_HUNTER_BIN)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._old_disabled = H._RUST_STATE["disabled"]
        H._RUST_STATE["disabled"] = False
        self.addCleanup(lambda: H._RUST_STATE.__setitem__("disabled", self._old_disabled))

    def test_boundaries_match_python_reference_bit_for_bit(self):
        ints = [0, 5, -3, 1000]
        floats = [0.8, 2.2, -1.5, 0.0, -0.0, 1e300]
        got = H._rust_boundaries(ints, list(floats))  # values, not bit patterns
        expected_ints = [v for c in ints for v in (c - 1, c, c + 1)]
        expected_float_bits = [
            _bits(v) for f in floats
            for v in (f, math.nextafter(f, math.inf), math.nextafter(f, -math.inf))]
        self.assertEqual(got[:len(expected_ints)], expected_ints)
        self.assertEqual([_bits(v) for v in got[len(expected_ints):]],
                         expected_float_bits)

    def test_cover_complete_at_t2_and_t3(self):
        dims = [[0, 1, 2], [10, 20, 30, 40], ["a", "b"]]
        rows, covered, total, t_used = H.cover(dims, random.Random(11), t=2)
        self.assertEqual((covered, total, t_used), (26, 26, 2))
        self.assertEqual(H._count_coverage_values(rows, dims, 2), (26, 26))

        rows3, covered3, total3, t3 = H.cover(dims, random.Random(11), t=3)
        self.assertEqual((covered3, total3, t3), (24, 24, 3))
        self.assertEqual(H._count_coverage_values(rows3, dims, 3), (24, 24))

    def test_real_engine_toolarge(self):
        with self.assertRaises(RuntimeError) as ctx:
            H._rust_cover([70000], 1, 1)
        self.assertIn("too large", str(ctx.exception))

    def test_engine_smoke_hunt_passes(self):
        rc = H.main(["--scale", "quick", "--hunts", "estimate,classify",
                     "--no-coverage", "--no-self-test"])
        self.assertEqual(rc, 0)
        self.assertFalse(H._RUST_STATE["disabled"],
                         "engine must stay enabled through a clean run")


if __name__ == "__main__":
    unittest.main()

"""Contract tests for the optional Rust directory scanner.

The Rust helper (`crates/odp-scanner`) is an accelerator, never a
requirement: Python output validation (`_parse_rust_output`) is tested here
without a binary, the no-binary fallback is tested against the real
scanner, and full Rust/Python parity is tested whenever the binary has
been built (skipped — loudly, with the build command — when it has not).

Local machines without a Rust toolchain therefore still run the whole
suite; CI builds the crate and runs the parity tests for real.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from odp_core.local_discovery import (
    LocalFilesystemDiscovery,
    _RustScannerError,
    _find_scanner_binary,
    _parse_rust_output,
)


def _entry_line(path="a.txt", kind="file", size=3, mtime=42):
    return json.dumps(
        {"path": path, "kind": kind, "size_bytes": size, "modified_at_ns": mtime})


def _summary_line(partial=False, warnings=()):
    return json.dumps({"summary": {"partial": partial, "warnings": list(warnings)}})


class RustOutputParsingTests(unittest.TestCase):
    def test_accepts_well_formed_output(self):
        text = "\n".join([
            _entry_line("folder", "directory", None, 10),
            _entry_line("folder/b.txt", "file", 5, 11),
            _summary_line(),
        ]) + "\n"
        entries, partial, warnings = _parse_rust_output(text, max_entries=10)
        self.assertEqual(
            [(e.relative_path, e.kind, e.size_bytes, e.modified_at_ns) for e in entries],
            [("folder", "directory", None, 10), ("folder/b.txt", "file", 5, 11)],
        )
        self.assertFalse(partial)
        self.assertEqual(warnings, [])

    def test_rejects_garbage_and_shape_violations(self):
        bad_outputs = [
            "",  # empty
            "not json\n",  # bad summary
            _entry_line() + "\n",  # missing summary line
            "\n".join([_entry_line("../escape"), _summary_line()]),
            "\n".join([_entry_line("/absolute"), _summary_line()]),
            "\n".join([_entry_line("a//b"), _summary_line()]),
            "\n".join([_entry_line("dup"), _entry_line("dup"), _summary_line()]),
            "\n".join([_entry_line("d", "directory", 4), _summary_line()]),  # dir with size
            "\n".join([_entry_line("f", "file", None), _summary_line()]),  # file without size
            "\n".join([_entry_line("f", "file", -1), _summary_line()]),  # negative size
            "\n".join([_entry_line("f", "file", 1, True), _summary_line()]),  # bool mtime
            "\n".join([_entry_line("x", "symlink", 1), _summary_line()]),  # unknown kind
            "\n".join([_entry_line("a"), _entry_line("b"), _summary_line()]),  # over limit below
        ]
        for text in bad_outputs:
            with self.subTest(text=text[:40]):
                with self.assertRaises(_RustScannerError):
                    _parse_rust_output(text, max_entries=1 if "over limit" in text or text.count(_entry_line("a")) else 10)


class ScannerDiscoveryTests(unittest.TestCase):
    def test_disable_switch_wins_over_override(self):
        env = {"ODP_DISABLE_RUST_SCANNER": "1", "ODP_SCANNER_BIN": os.sys.executable}
        with mock.patch.dict(os.environ, env):
            self.assertIsNone(_find_scanner_binary())

    def test_missing_binary_falls_back_to_python_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("hello", encoding="utf-8")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_text("world", encoding="utf-8")
            env = {"ODP_DISABLE_RUST_SCANNER": "1"}
            with mock.patch.dict(os.environ, env):
                result = LocalFilesystemDiscovery(root).scan()
            self.assertFalse(result.partial)
            self.assertEqual(
                [(e.relative_path, e.kind, e.size_bytes) for e in result.entries],
                [("a.txt", "file", 5), ("sub", "directory", None), ("sub/b.txt", "file", 5)],
            )


class RustPythonParityTests(unittest.TestCase):
    """Skipped until the binary is built; CI always builds it."""

    def setUp(self):
        self.binary = _find_scanner_binary()
        if self.binary is None:
            self.skipTest(
                "odp-scanner not built; run: "
                "cargo build --release --manifest-path crates/odp-scanner/Cargo.toml")

    @staticmethod
    def _fixture_tree(root: Path) -> None:
        (root / "a.txt").write_text("hello", encoding="utf-8")
        (root / "sub" / "deep").mkdir(parents=True)
        (root / "sub" / "b.bin").write_bytes(b"\x00\x01")
        (root / "sub" / "deep" / "c.txt").write_text("x", encoding="utf-8")
        try:
            (root / "escape").symlink_to(root, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass

    def test_complete_scan_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture_tree(root)
            with mock.patch.dict(os.environ, {"ODP_DISABLE_RUST_SCANNER": "1"}):
                python_result = LocalFilesystemDiscovery(root).scan()
            rust_result = LocalFilesystemDiscovery(root).scan()
            self.assertEqual(rust_result.entries, python_result.entries)
            self.assertEqual(rust_result.partial, python_result.partial)
            self.assertEqual(set(rust_result.warnings), set(python_result.warnings))

    def test_depth_limit_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture_tree(root)
            with mock.patch.dict(os.environ, {"ODP_DISABLE_RUST_SCANNER": "1"}):
                python_result = LocalFilesystemDiscovery(root, max_depth=1).scan()
            rust_result = LocalFilesystemDiscovery(root, max_depth=1).scan()
            self.assertEqual(rust_result.entries, python_result.entries)
            self.assertTrue(rust_result.partial)
            self.assertTrue(python_result.partial)

    def test_empty_directory_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rust_result = LocalFilesystemDiscovery(root).scan()
            self.assertEqual(rust_result.entries, ())
            self.assertFalse(rust_result.partial)


if __name__ == "__main__":
    unittest.main()

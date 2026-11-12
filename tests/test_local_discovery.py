import tempfile
import unittest
from pathlib import Path

from odp_core.local_discovery import LocalDiscoveryError, LocalFilesystemDiscovery


class LocalDiscoveryTests(unittest.TestCase):
    def test_lists_metadata_without_reading_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("secret-content", encoding="utf-8")
            (root / "folder").mkdir()
            (root / "folder" / "b.bin").write_bytes(b"\\x00\\x01")
            result = LocalFilesystemDiscovery(root).scan()
            self.assertFalse(result.partial)
            self.assertEqual(
                [(entry.relative_path, entry.kind) for entry in result.entries],
                [("a.txt", "file"), ("folder", "directory"), ("folder/b.bin", "file")],
            )
            self.assertNotIn("secret-content", repr(result))

    def test_rejects_missing_file_and_symlink_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery(root / "missing")
            file_path = root / "file"
            file_path.write_text("x")
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery(file_path)
            link = root / "link"
            try:
                link.symlink_to(root, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation is not available")
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery(link)

    def test_skips_nested_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / (root.name + "-outside")
            outside.mkdir()
            (outside / "private.txt").write_text("do not scan")
            try:
                (root / "escape").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                (outside / "private.txt").unlink()
                outside.rmdir()
                self.skipTest("symlink creation is not available")
            try:
                result = LocalFilesystemDiscovery(root).scan()
                self.assertEqual(result.entries, ())
                self.assertTrue(result.warnings)
                self.assertFalse(
                    any("private.txt" in item.relative_path for item in result.entries)
                )
            finally:
                (root / "escape").unlink(missing_ok=True)
                (outside / "private.txt").unlink(missing_ok=True)
                outside.rmdir()

    def test_depth_limit_is_explicitly_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "one" / "two"
            nested.mkdir(parents=True)
            (nested / "data.txt").write_text("x")
            result = LocalFilesystemDiscovery(root, max_depth=1).scan()
            self.assertTrue(result.partial)
            self.assertIn("one", [entry.relative_path for entry in result.entries])
            self.assertFalse(
                any(entry.relative_path == "one/two/data.txt" for entry in result.entries)
            )

    def test_entry_limit_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b", "c"):
                (root / name).write_text(name)
            result = LocalFilesystemDiscovery(root, max_entries=2).scan()
            self.assertTrue(result.partial)
            self.assertEqual(len(result.entries), 2)
            self.assertIn("entry limit reached; scan is incomplete", result.warnings)

    def test_exact_entry_limit_is_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                (root / name).write_text(name)
            result = LocalFilesystemDiscovery(root, max_entries=2).scan()
            self.assertFalse(result.partial)
            self.assertEqual(len(result.entries), 2)

    def test_rejects_invalid_limits_and_empty_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery("")
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery(tmp, max_depth=0)
            with self.assertRaises(LocalDiscoveryError):
                LocalFilesystemDiscovery(tmp, max_entries=0)


if __name__ == "__main__":
    unittest.main()

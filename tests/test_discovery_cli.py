import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import main


class DiscoveryCliTests(unittest.TestCase):
    def test_local_discovery_requires_database_outside_scan_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "scan"
            root.mkdir()
            inside = root / "registry.sqlite3"
            with patch("sys.stderr"):
                code = main(["discover-local", "--root", str(root), "--db", str(inside)])
            self.assertEqual(code, 2)
            self.assertFalse(inside.exists())

    def test_local_discovery_writes_only_to_explicit_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "scan"
            root.mkdir()
            (root / "file.txt").write_text("secret body")
            registry = Path(tmp) / "registry.sqlite3"
            code = main(["discover-local", "--root", str(root), "--db", str(registry)])
            self.assertEqual(code, 0)
            self.assertTrue(registry.exists())

    def test_github_discovery_requires_runtime_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {}, clear=True):
                code = main(["discover-github", "--allow", "owner/repo",
                             "--db", str(Path(tmp) / "registry.sqlite3")])
            self.assertEqual(code, 2)
            self.assertFalse((Path(tmp) / "registry.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()

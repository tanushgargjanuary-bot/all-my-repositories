import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import main
from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry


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
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("odp_core.cli.shutil.which", return_value=None),
            ):
                code = main(
                    [
                        "discover-github",
                        "--allow",
                        "owner/repo",
                        "--db",
                        str(Path(tmp) / "registry.sqlite3"),
                    ]
                )
            self.assertEqual(code, 2)
            self.assertFalse((Path(tmp) / "registry.sqlite3").exists())

    def test_repos_list_show_and_context_use_persisted_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "portfolio.sqlite3"
            reg = ProviderRegistry(db)
            reg.record(
                ResourceObservation(
                    provider="github",
                    provider_resource_id="77",
                    resource_type="repository",
                    display_name="owner/demo",
                    classification="public",
                    source_uri="https://github.com/owner/demo",
                    canonical_uri="https://github.com/owner/demo",
                    observed_at=datetime.now(UTC),
                    metadata={
                        "full_name": "owner/demo",
                        "visibility": "public",
                        "default_branch": "main",
                        "description": "demo project",
                        "archived": False,
                    },
                )
            )
            output = Path(tmp) / "context.md"
            with patch("sys.stdout"):
                self.assertEqual(main(["repos-list", "--db", str(db), "--query", "demo"]), 0)
                self.assertEqual(main(["repos-show", "owner/demo", "--db", str(db)]), 0)
                self.assertEqual(
                    main(["context", "owner/demo", "--db", str(db), "--output", str(output)]), 0
                )
            self.assertIn("owner/demo", output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

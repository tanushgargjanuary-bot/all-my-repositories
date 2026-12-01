"""End-to-end tests for the operator workflows the documentation promises.

These run the real ``main`` entry point against disposable directories, so a command that
is documented but not wired up fails here rather than in an operator's terminal.
"""

import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import STORE_FILES, _packet_filename, main


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def run_cli(self, argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        self.assertEqual(code, expect, f"{argv} -> {code}; stderr={err.getvalue()}")
        return out.getvalue(), err.getvalue()

    def run_cli_json(self, argv, expect=0):
        out, _ = self.run_cli(argv, expect)
        return json.loads(out)


class InitTests(CliTestCase):
    def test_init_creates_every_store_the_documented_workflow_uses(self):
        report = self.run_cli_json(["init", "--data-dir", str(self.root / "ops")])
        self.assertEqual(set(report["databases"]), set(STORE_FILES))
        for filename in STORE_FILES.values():
            path = self.root / "ops" / filename
            self.assertTrue(path.is_file(), f"{filename} was not created")
            with sqlite3.connect(path) as db:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
            self.assertTrue(tables, f"{filename} has no schema")
        self.assertIn("odp consistency", report["next"])

    def test_init_is_idempotent(self):
        first = self.run_cli_json(["init", "--data-dir", str(self.root / "ops")])
        second = self.run_cli_json(["init", "--data-dir", str(self.root / "ops")])
        self.assertIn("(created)", first["databases"]["security"])
        self.assertNotIn("(created)", second["databases"]["security"])

    def test_operational_commands_default_to_the_stores_init_created(self):
        """No flags: health, backup, verify and restore must all use ODP_DATA_DIR."""
        data = self.root / "ops"
        self.run_cli(["init", "--data-dir", str(data)])
        with patch.dict(os.environ, {"ODP_DATA_DIR": str(data)}, clear=False):
            self.assertTrue(self.run_cli_json(["health"])["healthy"])
            self.run_cli(["backup", "--output", str(self.root / "snap")])
            self.run_cli_json(["verify-backup", str(self.root / "snap")])
            restored = self.run_cli_json(
                ["restore", str(self.root / "snap"), "--output", str(self.root / "restored")]
            )
        self.assertTrue(restored["restored"])

    def test_empty_inventory_is_an_actionable_error(self):
        data = self.root / "ops"
        self.run_cli(["init", "--data-dir", str(data)])
        with patch.dict(os.environ, {"ODP_DATA_DIR": str(data)}, clear=False):
            _, err = self.run_cli(["sync-security"], expect=2)
        self.assertIn("discover-github", err)

    def test_health_is_green_immediately_after_init(self):
        self.run_cli(["init", "--data-dir", str(self.root / "ops")])
        report = self.run_cli_json(
            [
                "health",
                "--db",
                f"security={self.root / 'ops' / STORE_FILES['security']}",
                "--db",
                f"registry={self.root / 'ops' / STORE_FILES['registry']}",
            ]
        )
        self.assertTrue(report["healthy"])

    def test_consistency_is_green_on_a_fresh_installation(self):
        data = self.root / "ops"
        self.run_cli(["init", "--data-dir", str(data)])
        report = self.run_cli_json(
            [
                "consistency",
                "--security-db",
                str(data / STORE_FILES["security"]),
                "--registry-db",
                str(data / STORE_FILES["registry"]),
                "--orchestration-db",
                str(data / STORE_FILES["orchestration"]),
                "--intelligence-db",
                str(data / STORE_FILES["intelligence"]),
            ]
        )
        self.assertTrue(report["healthy"], report)


class ConfigTests(CliTestCase):
    def test_config_reports_every_environment_variable_it_honours(self):
        with patch.dict(
            os.environ,
            {
                "ODP_ENV": "test",
                "ODP_LOG_LEVEL": "WARNING",
                "ODP_DATA_DIR": str(self.root / "custom"),
                "ODP_MAX_TASK_SECONDS": "42",
                "ODP_MAX_TASK_COST_UNITS": "7",
            },
            clear=False,
        ):
            report = self.run_cli_json(["config"])
        self.assertEqual(report["environment"], "test")
        self.assertEqual(report["log_level"], "WARNING")
        self.assertEqual(report["max_task_seconds"], 42)
        self.assertEqual(report["max_task_cost_units"], 7)
        self.assertEqual(report["data_dir"], str(self.root / "custom"))
        self.assertTrue(report["databases"]["security"].startswith(str(self.root / "custom")))

    def test_invalid_configuration_is_a_clean_usage_error(self):
        with patch.dict(os.environ, {"ODP_LOG_LEVEL": "TRACE"}, clear=False):
            _, err = self.run_cli(["config"], expect=2)
        self.assertIn("ODP_LOG_LEVEL", err)

    def test_production_requires_an_explicit_data_directory(self):
        with patch.dict(os.environ, {"ODP_ENV": "production", "ODP_DATA_DIR": ""}, clear=False):
            _, err = self.run_cli(["repos-list"], expect=2)
        self.assertIn("ODP_DATA_DIR", err)


class SyncSecurityTests(CliTestCase):
    def _populate_registry(self):
        data = self.root / "ops"
        self.run_cli(["init", "--data-dir", str(data)])
        scan_root = self.root / "scanme"
        scan_root.mkdir()
        (scan_root / "a.txt").write_text("hello", encoding="utf-8")
        self.run_cli(
            [
                "discover-local",
                "--root",
                str(scan_root),
                "--db",
                str(data / STORE_FILES["registry"]),
            ]
        )
        return data

    def test_sync_registers_resources_inactively_by_default(self):
        data = self._populate_registry()
        report = self.run_cli_json(
            [
                "sync-security",
                "--db",
                str(data / STORE_FILES["registry"]),
                "--security-db",
                str(data / STORE_FILES["security"]),
            ]
        )
        self.assertGreater(report["resources_registered"], 0)
        self.assertFalse(report["active"])
        self.assertIn("not authorisation", report["note"])
        with sqlite3.connect(data / STORE_FILES["security"]) as db:
            active = {row[0] for row in db.execute("SELECT DISTINCT active FROM resources")}
        self.assertEqual(active, {0}, "registration must not grant access")

    def test_sync_then_consistency_is_clean(self):
        data = self._populate_registry()
        args = [
            "--security-db",
            str(data / STORE_FILES["security"]),
            "--registry-db",
            str(data / STORE_FILES["registry"]),
            "--orchestration-db",
            str(data / STORE_FILES["orchestration"]),
            "--intelligence-db",
            str(data / STORE_FILES["intelligence"]),
        ]
        before = self.run_cli_json(["consistency", *args], expect=2)
        self.assertTrue(before["findings"], "unsynced resources must be reported as drift")
        self.run_cli(
            [
                "sync-security",
                "--db",
                str(data / STORE_FILES["registry"]),
                "--security-db",
                str(data / STORE_FILES["security"]),
            ]
        )
        after = self.run_cli_json(["consistency", *args])
        self.assertTrue(after["healthy"], after)

    def test_sync_refuses_a_missing_inventory(self):
        _, err = self.run_cli(
            [
                "sync-security",
                "--db",
                str(self.root / "absent.sqlite3"),
                "--security-db",
                str(self.root / "security.sqlite3"),
            ],
            expect=2,
        )
        self.assertIn("discover-github", err)


class PacketFilenameTests(unittest.TestCase):
    def test_packet_names_cannot_escape_the_output_directory(self):
        self.assertEqual(_packet_filename("../../etc/passwd", "1"), "etc-passwd--1.json")
        self.assertNotIn("/", _packet_filename("owner/repo", "1"))
        self.assertEqual(_packet_filename("owner/repo", "1"), "owner-repo--1.json")
        self.assertEqual(_packet_filename("", ""), "repository--unknown.json")
        self.assertLessEqual(len(_packet_filename("x" * 500, "1")), 140)


if __name__ == "__main__":
    unittest.main()

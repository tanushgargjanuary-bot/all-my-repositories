import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from odp_core.operations import (
    OperationsError, create_backup, health_check, restore_backup, verify_backup,
)


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "source.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE sample (value TEXT)")
            conn.execute("INSERT INTO sample VALUES ('before')")
            conn.commit()

    def tearDown(self):
        self.temp.cleanup()

    def test_health_checks_integrity_and_missing_files(self):
        result = health_check({"main": self.db, "missing": self.root / "missing.db"})
        self.assertFalse(result["healthy"])
        self.assertEqual(result["databases"][0]["integrity"], "ok")
        self.assertFalse(result["databases"][1]["present"])

    def test_backup_and_restore_round_trip(self):
        backup = create_backup({"security": self.db}, self.root / "backup")
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO sample VALUES ('after')")
        self.assertTrue(verify_backup(backup)["valid"])
        restored = restore_backup(backup, self.root / "restored")
        with sqlite3.connect(restored[0]) as conn:
            values = conn.execute("SELECT value FROM sample").fetchall()
        self.assertEqual(values, [("before",)])

    def test_refuses_existing_backup_and_restore_destinations(self):
        backup = create_backup({"main": self.db}, self.root / "backup")
        with self.assertRaises(FileExistsError):
            create_backup({"main": self.db}, backup)
        with self.assertRaises(FileExistsError):
            restore_backup(backup, self.root / "backup")

    def test_detects_tampered_snapshot(self):
        backup = create_backup({"main": self.db}, self.root / "backup")
        snapshot = backup / "main.sqlite3"
        snapshot.write_bytes(snapshot.read_bytes() + b"tamper")
        with self.assertRaises(OperationsError):
            verify_backup(backup)

    def test_rejects_manifest_path_traversal(self):
        backup = create_backup({"main": self.db}, self.root / "backup")
        manifest = json.loads((backup / "manifest.json").read_text())
        manifest["databases"][0]["file"] = "../escape.sqlite3"
        (backup / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(OperationsError):
            verify_backup(backup)

    def test_backup_requires_real_database_and_safe_names(self):
        with self.assertRaises(OperationsError):
            create_backup({"main": self.root / "absent.db"}, self.root / "bad")
        with self.assertRaises(ValueError):
            create_backup({"../escape": self.db}, self.root / "bad2")


if __name__ == "__main__":
    unittest.main()

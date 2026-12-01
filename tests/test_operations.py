import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from odp_core.operations import (
    OperationsError,
    consistency_check,
    create_backup,
    health_check,
    resolve_interrupted_action,
    restore_backup,
    verify_backup,
)


def _seed_registry(path, resource_ids):
    """Create a real provider registry and insert resource identities directly.

    The consistency check reads the owning module's schema, so a hand-rolled ``resources``
    table would test a database shape the application never creates.
    """
    from odp_core.provider_registry import ProviderRegistry

    ProviderRegistry(path)
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO provider_resources(resource_id,provider,provider_resource_id,"
            "resource_type,display_name,canonical_uri,classification,enabled) "
            "VALUES(?,?,?,?,?,?,?,0)",
            [(rid, "github", rid, "repository", rid, None, "public") for rid in resource_ids],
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

    def test_backup_rejects_empty_unsafe_and_missing_sources(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            create_backup({}, self.root / "empty")
        with self.assertRaisesRegex(ValueError, "safe identifiers"):
            create_backup({"../escape": self.db}, self.root / "unsafe")
        with self.assertRaisesRegex(OperationsError, "source database is missing"):
            create_backup({"missing": self.root / "gone.sqlite"}, self.root / "missing")
        self.assertFalse((self.root / "missing").exists())

    def test_backup_verification_fails_closed_on_invalid_manifests(self):
        backup = self.root / "bad-backup"
        backup.mkdir()
        with self.assertRaisesRegex(OperationsError, "manifest is missing or invalid"):
            verify_backup(backup)
        manifest = backup / "manifest.json"
        manifest.write_text("not-json", encoding="utf-8")
        with self.assertRaisesRegex(OperationsError, "manifest is missing or invalid"):
            verify_backup(backup)
        manifest.write_text(json.dumps({"format_version": 99, "databases": []}), encoding="utf-8")
        with self.assertRaisesRegex(OperationsError, "unsupported backup manifest"):
            verify_backup(backup)
        manifest.write_text(
            json.dumps({"format_version": 1, "databases": [None]}), encoding="utf-8"
        )
        with self.assertRaisesRegex(OperationsError, "invalid manifest entry"):
            verify_backup(backup)
        manifest.write_text(json.dumps({"format_version": 1, "databases": []}), encoding="utf-8")
        with self.assertRaisesRegex(OperationsError, "no databases"):
            verify_backup(backup)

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

    def test_health_check_reports_corruption_and_rejects_invalid_names(self):
        corrupt = self.root / "corrupt.db"
        corrupt.write_bytes(b"not a sqlite database")
        result = health_check({"corrupt": corrupt, "valid": self.db})
        self.assertFalse(result["healthy"])
        self.assertEqual(result["databases"][0]["integrity"], "failed")
        with self.assertRaisesRegex(ValueError, "invalid database name"):
            health_check({"../escape": self.db})

    def test_consistency_check_reports_each_cross_store_invariant(self):
        security, registry, orchestration, intelligence = [
            self.root / f"{name}.db"
            for name in ("security-all", "registry-all", "orchestration-all", "intelligence-all")
        ]
        with sqlite3.connect(security) as db:
            db.executescript(
                "CREATE TABLE resources(resource_id TEXT); CREATE TABLE grants(task_id TEXT);"
            )
            db.executemany(
                "INSERT INTO resources VALUES (?)", [("stale-resource",), ("res-mismatch",)]
            )
            db.execute("INSERT INTO grants VALUES ('task-has-grant')")
        _seed_registry(registry, ["unsecured-resource", "res-mismatch"])
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE agents(agent_id TEXT);
                CREATE TABLE tasks(task_id TEXT, agent_id TEXT, status TEXT);
                CREATE TABLE action_runs(action_id TEXT, task_id TEXT, resource_id TEXT, status TEXT, created_at TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(action_id TEXT, resource_id TEXT);
            """)
            db.execute("INSERT INTO agents VALUES ('agent-present')")
            db.executemany(
                "INSERT INTO tasks VALUES (?, ?, ?)",
                [
                    ("task-active-no-grant", "agent-present", "running"),
                    ("task-missing-agent", "agent-gone", "queued"),
                    ("task-has-grant", "agent-present", "running"),
                ],
            )
            db.executemany(
                "INSERT INTO action_runs VALUES (?, ?, ?, ?, ?, ?)",
                [
                    ("missing-lock", "task-has-grant", "res", "running", "t0", "t1"),
                    (
                        "wrong-lock",
                        "task-has-grant",
                        "res-a",
                        "reconciliation_required",
                        "t0",
                        "t1",
                    ),
                    ("terminal-lock", "task-has-grant", "res-b", "succeeded", "t0", "t1"),
                ],
            )
            db.executemany(
                "INSERT INTO resource_locks VALUES (?, ?)",
                [
                    ("wrong-lock", "res-other"),
                    ("terminal-lock", "res-b"),
                    ("orphan-lock", "res-c"),
                ],
            )
        with sqlite3.connect(intelligence) as db:
            db.executescript(
                "CREATE TABLE knowledge_entries(resource_id TEXT); CREATE TABLE project_relationships(relationship_id TEXT, source_resource_id TEXT, target_resource_id TEXT);"
            )
            db.execute("INSERT INTO knowledge_entries VALUES ('knowledge-only')")
            db.execute(
                "INSERT INTO project_relationships VALUES ('bad-link', 'res-mismatch', 'missing-target')"
            )
        result = consistency_check(
            security_db=security,
            registry_db=registry,
            orchestration_db=orchestration,
            intelligence_db=intelligence,
        )
        kinds = {finding["kind"] for finding in result["findings"]}
        self.assertFalse(result["healthy"])
        self.assertTrue(
            {
                "resource_missing_security_record",
                "security_resource_missing_registry_record",
                "task_missing_agent",
                "active_task_missing_security_grant",
                "active_action_missing_resource_lock",
                "action_lock_resource_mismatch",
                "terminal_action_retains_resource_lock",
                "orphan_resource_lock",
                "knowledge_resource_missing_registry_record",
                "relationship_endpoint_missing_registry_record",
            }
            <= kinds
        )
        unresolved = {item["action_id"]: item for item in result["unresolved_actions"]}
        self.assertEqual(set(unresolved), {"missing-lock", "wrong-lock"})
        self.assertFalse(unresolved["missing-lock"]["lock_held"])
        self.assertTrue(unresolved["wrong-lock"]["lock_held"])

    def test_consistency_check_fails_closed_for_missing_database_and_schema(self):
        missing = self.root / "missing.sqlite"
        with self.assertRaisesRegex(OperationsError, "not readable"):
            consistency_check(
                security_db=missing,
                registry_db=missing,
                orchestration_db=missing,
                intelligence_db=missing,
            )
        empty = self.root / "empty.sqlite"
        sqlite3.connect(empty).close()
        with self.assertRaisesRegex(OperationsError, "could not inspect database"):
            consistency_check(
                security_db=empty,
                registry_db=empty,
                orchestration_db=empty,
                intelligence_db=empty,
            )

    def test_cross_store_consistency_reports_orphans_and_unresolved_actions(self):
        security, registry, orchestration, intelligence = [
            self.root / f"{n}.db" for n in ("security", "registry", "orchestration", "intelligence")
        ]
        with sqlite3.connect(security) as db:
            db.executescript(
                "CREATE TABLE resources(resource_id TEXT PRIMARY KEY); CREATE TABLE grants(task_id TEXT PRIMARY KEY);"
            )
        _seed_registry(registry, ["res-a"])
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE agents(agent_id TEXT PRIMARY KEY);
                CREATE TABLE tasks(task_id TEXT, agent_id TEXT, status TEXT);
                CREATE TABLE action_runs(action_id TEXT, task_id TEXT, resource_id TEXT, status TEXT, created_at TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(action_id TEXT, resource_id TEXT);
            """)
            db.execute("INSERT INTO tasks VALUES ('task-a','agent-a','running')")
            db.execute(
                "INSERT INTO action_runs VALUES ('act-a','task-a','res-a','reconciliation_required','now','now')"
            )
            db.execute("INSERT INTO resource_locks VALUES ('act-a','res-a')")
        with sqlite3.connect(intelligence) as db:
            db.executescript(
                "CREATE TABLE knowledge_entries(resource_id TEXT); CREATE TABLE project_relationships(relationship_id TEXT,source_resource_id TEXT,target_resource_id TEXT);"
            )
        result = consistency_check(
            security_db=security,
            registry_db=registry,
            orchestration_db=orchestration,
            intelligence_db=intelligence,
        )
        self.assertFalse(result["healthy"])
        self.assertEqual(len(result["unresolved_actions"]), 1)
        kinds = {item["kind"] for item in result["findings"]}
        self.assertIn("resource_missing_security_record", kinds)
        self.assertIn("task_missing_agent", kinds)
        self.assertIn("active_task_missing_security_grant", kinds)

    def test_operator_resolution_releases_only_matching_reconciliation_lock(self):
        orchestration, security = self.root / "orchestration.db", self.root / "security.db"
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE action_runs(action_id TEXT PRIMARY KEY, task_id TEXT, resource_id TEXT, status TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(resource_id TEXT PRIMARY KEY, action_id TEXT, acquired_at TEXT);
            """)
            db.execute(
                "INSERT INTO action_runs VALUES ('act-1','task-1','res-1','reconciliation_required','now')"
            )
            db.execute("INSERT INTO resource_locks VALUES ('res-1','act-1','now')")
        result = resolve_interrupted_action(
            orchestration_db=orchestration,
            security_db=security,
            action_id="act-1",
            outcome="succeeded",
            observed_revision="rev-2",
            evidence="provider audit record 123",
            operator_id="local-admin",
        )
        self.assertTrue(result["resource_lock_released"])
        with sqlite3.connect(orchestration) as db:
            self.assertEqual(
                db.execute("SELECT status FROM action_runs").fetchone()[0], "succeeded"
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0], 0)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM operator_resolutions").fetchone()[0], 1
            )
        with sqlite3.connect(security) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 2)

    def test_operator_resolution_rejects_running_action(self):
        orchestration, security = self.root / "orchestration.db", self.root / "security.db"
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE action_runs(action_id TEXT PRIMARY KEY, task_id TEXT, resource_id TEXT, status TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(resource_id TEXT PRIMARY KEY, action_id TEXT, acquired_at TEXT);
            """)
            db.execute("INSERT INTO action_runs VALUES ('act-1','task-1','res-1','running','now')")
            db.execute("INSERT INTO resource_locks VALUES ('res-1','act-1','now')")
        with self.assertRaises(OperationsError):
            resolve_interrupted_action(
                orchestration_db=orchestration,
                security_db=security,
                action_id="act-1",
                outcome="failed",
                observed_revision="rev-2",
                evidence="provider checked",
                operator_id="local-admin",
            )

    def test_backup_requires_real_database_and_safe_names(self):
        with self.assertRaises(OperationsError):
            create_backup({"main": self.root / "absent.db"}, self.root / "bad")
        with self.assertRaises(ValueError):
            create_backup({"../escape": self.db}, self.root / "bad2")


if __name__ == "__main__":
    unittest.main()

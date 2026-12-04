import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from odp_core.operations import (
    OperationsError, create_backup, health_check, restore_backup, verify_backup, consistency_check, resolve_interrupted_action,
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

    def test_cross_store_consistency_reports_orphans_and_unresolved_actions(self):
        security, registry, orchestration, intelligence = [self.root / f"{n}.db" for n in ("security","registry","orchestration","intelligence")]
        with sqlite3.connect(security) as db:
            db.executescript("CREATE TABLE resources(resource_id TEXT PRIMARY KEY); CREATE TABLE grants(task_id TEXT PRIMARY KEY);")
        with sqlite3.connect(registry) as db:
            db.execute("CREATE TABLE resources(resource_id TEXT PRIMARY KEY)")
            db.execute("INSERT INTO resources VALUES ('res-a')")
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE agents(agent_id TEXT PRIMARY KEY);
                CREATE TABLE tasks(task_id TEXT, agent_id TEXT, status TEXT);
                CREATE TABLE action_runs(action_id TEXT, task_id TEXT, resource_id TEXT, status TEXT, created_at TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(action_id TEXT, resource_id TEXT);
            """)
            db.execute("INSERT INTO tasks VALUES ('task-a','agent-a','running')")
            db.execute("INSERT INTO action_runs VALUES ('act-a','task-a','res-a','reconciliation_required','now','now')")
            db.execute("INSERT INTO resource_locks VALUES ('act-a','res-a')")
        with sqlite3.connect(intelligence) as db:
            db.executescript("CREATE TABLE knowledge_entries(resource_id TEXT); CREATE TABLE project_relationships(relationship_id TEXT,source_resource_id TEXT,target_resource_id TEXT);")
        result = consistency_check(security_db=security, registry_db=registry,
            orchestration_db=orchestration, intelligence_db=intelligence)
        self.assertFalse(result["healthy"])
        self.assertEqual(len(result["unresolved_actions"]), 1)
        kinds = {item["kind"] for item in result["findings"]}
        self.assertIn("resource_missing_security_record", kinds)
        self.assertIn("task_missing_agent", kinds)
        self.assertIn("active_task_missing_security_grant", kinds)

    def test_portfolio_workflow_consistency_reports_dangling_references(self):
        security, registry, orchestration, intelligence, workflow = [
            self.root / f"{name}.db"
            for name in ("security2", "registry2", "orchestration2", "intelligence2", "workflow")
        ]
        with sqlite3.connect(security) as db:
            db.executescript("""
                CREATE TABLE resources(resource_id TEXT PRIMARY KEY);
                CREATE TABLE grants(task_id TEXT PRIMARY KEY);
            """)
        with sqlite3.connect(registry) as db:
            db.executescript("""
                CREATE TABLE resources(
                    resource_id TEXT PRIMARY KEY, provider TEXT, provider_id TEXT
                );
                INSERT INTO resources VALUES ('res-a','github','77');
            """)
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE agents(agent_id TEXT PRIMARY KEY);
                CREATE TABLE tasks(task_id TEXT, agent_id TEXT, status TEXT);
                CREATE TABLE action_runs(action_id TEXT, task_id TEXT, resource_id TEXT,
                    status TEXT, created_at TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(action_id TEXT, resource_id TEXT);
            """)
        with sqlite3.connect(intelligence) as db:
            db.executescript("""
                CREATE TABLE knowledge_entries(resource_id TEXT);
                CREATE TABLE project_relationships(
                    relationship_id TEXT, source_resource_id TEXT, target_resource_id TEXT
                );
            """)
        with sqlite3.connect(workflow) as db:
            db.executescript("""
                CREATE TABLE agent_grants(grant_id TEXT, resource_id TEXT);
                CREATE TABLE workflow_tasks(task_id TEXT, targets_json TEXT);
                CREATE TABLE repo_snapshots(snapshot_id TEXT, provider TEXT, native_id TEXT);
                CREATE TABLE scan_runs(scan_id TEXT, provider TEXT);
                CREATE TABLE scan_items(scan_id TEXT, native_id TEXT);
                CREATE TABLE proposals(
                    proposal_id TEXT, task_id TEXT, resource_id TEXT, base_revision TEXT
                );
                INSERT INTO agent_grants VALUES ('grant-1','missing-grant-resource');
                INSERT INTO workflow_tasks VALUES (
                    'task-1','{"res-a":"rev-1","missing-task-resource":"rev-2"}'
                );
                INSERT INTO repo_snapshots VALUES ('snapshot-1','github','999');
                INSERT INTO scan_runs VALUES ('scan-1','github');
                INSERT INTO scan_items VALUES ('scan-1','888');
                INSERT INTO proposals VALUES ('proposal-1','task-1','res-a','stale-revision');
            """)
        result = consistency_check(
            security_db=security, registry_db=registry,
            orchestration_db=orchestration, intelligence_db=intelligence,
            workflow_db=workflow,
        )
        self.assertFalse(result["healthy"])
        self.assertTrue(result["portfolio_workflow_checked"])
        kinds = {item["kind"] for item in result["findings"]}
        self.assertIn("workflow_grant_missing_registry_resource", kinds)
        self.assertIn("workflow_task_target_missing_registry_resource", kinds)
        self.assertIn("workflow_snapshot_missing_registry_resource", kinds)
        self.assertIn("workflow_scan_item_missing_registry_resource", kinds)
        self.assertIn("proposal_base_revision_mismatch", kinds)

    def test_portfolio_workflow_consistency_handles_malformed_task_targets(self):
        security, registry, orchestration, intelligence, workflow = [
            self.root / f"{name}.db"
            for name in ("security3", "registry3", "orchestration3", "intelligence3", "workflow3")
        ]
        schemas = (
            (security, "CREATE TABLE resources(resource_id TEXT); CREATE TABLE grants(task_id TEXT);"),
            (registry, "CREATE TABLE resources(resource_id TEXT,provider TEXT,provider_id TEXT);"),
            (orchestration, "CREATE TABLE agents(agent_id TEXT); CREATE TABLE tasks(task_id TEXT,agent_id TEXT,status TEXT); CREATE TABLE action_runs(action_id TEXT,task_id TEXT,resource_id TEXT,status TEXT,created_at TEXT,updated_at TEXT); CREATE TABLE resource_locks(action_id TEXT,resource_id TEXT);"),
            (intelligence, "CREATE TABLE knowledge_entries(resource_id TEXT); CREATE TABLE project_relationships(relationship_id TEXT,source_resource_id TEXT,target_resource_id TEXT);"),
            (workflow, "CREATE TABLE agent_grants(grant_id TEXT,resource_id TEXT); CREATE TABLE workflow_tasks(task_id TEXT,targets_json TEXT); CREATE TABLE repo_snapshots(snapshot_id TEXT,provider TEXT,native_id TEXT); CREATE TABLE scan_runs(scan_id TEXT,provider TEXT); CREATE TABLE scan_items(scan_id TEXT,native_id TEXT); CREATE TABLE proposals(proposal_id TEXT,task_id TEXT,resource_id TEXT,base_revision TEXT);"),
        )
        for path, schema in schemas:
            with sqlite3.connect(path) as db:
                db.executescript(schema)
        with sqlite3.connect(workflow) as db:
            db.execute("INSERT INTO workflow_tasks VALUES ('bad-task','not-json')")
        result = consistency_check(
            security_db=security, registry_db=registry,
            orchestration_db=orchestration, intelligence_db=intelligence,
            workflow_db=workflow,
        )
        self.assertIn("workflow_task_targets_malformed",
                      {item["kind"] for item in result["findings"]})

    def test_operator_resolution_releases_only_matching_reconciliation_lock(self):
        orchestration, security = self.root / "orchestration.db", self.root / "security.db"
        with sqlite3.connect(orchestration) as db:
            db.executescript("""
                CREATE TABLE action_runs(action_id TEXT PRIMARY KEY, task_id TEXT, resource_id TEXT, status TEXT, updated_at TEXT);
                CREATE TABLE resource_locks(resource_id TEXT PRIMARY KEY, action_id TEXT, acquired_at TEXT);
            """)
            db.execute("INSERT INTO action_runs VALUES ('act-1','task-1','res-1','reconciliation_required','now')")
            db.execute("INSERT INTO resource_locks VALUES ('res-1','act-1','now')")
        result = resolve_interrupted_action(orchestration_db=orchestration, security_db=security,
            action_id="act-1", outcome="succeeded", observed_revision="rev-2",
            evidence="provider audit record 123", operator_id="local-admin")
        self.assertTrue(result["resource_lock_released"])
        with sqlite3.connect(orchestration) as db:
            self.assertEqual(db.execute("SELECT status FROM action_runs").fetchone()[0], "succeeded")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM resource_locks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM operator_resolutions").fetchone()[0], 1)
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
            resolve_interrupted_action(orchestration_db=orchestration, security_db=security,
                action_id="act-1", outcome="failed", observed_revision="rev-2",
                evidence="provider checked", operator_id="local-admin")

    def test_backup_requires_real_database_and_safe_names(self):
        with self.assertRaises(OperationsError):
            create_backup({"main": self.root / "absent.db"}, self.root / "bad")
        with self.assertRaises(ValueError):
            create_backup({"../escape": self.db}, self.root / "bad2")


if __name__ == "__main__":
    unittest.main()

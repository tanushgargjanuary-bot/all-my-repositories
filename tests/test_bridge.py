import tempfile
import unittest
from pathlib import Path

from meta_tools.bridge import build_trigger_cmd, init_db


class BridgeTests(unittest.TestCase):
    def test_init_db_creates_runs_table_and_accepts_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "context.db"
            conn = init_db(db_path)
            conn.execute(
                "INSERT INTO runs (req_id, action, target_repo, run_id, conclusion, timestamp) "
                "VALUES ('r1', 'exec', 'DistroBridge', 123, 'success', '2026-12-04T00:00:00Z')"
            )
            conn.commit()
            row = conn.execute("SELECT req_id, action, target_repo FROM runs WHERE req_id='r1'").fetchone()
            conn.close()
            self.assertEqual(row, ("r1", "exec", "DistroBridge"))

    def test_build_trigger_cmd_for_fetch_exec_dispatch(self):
        fetch_cmd = build_trigger_cmd("fetch", "MinoCraft", "req-1", "README.md")
        self.assertIn("fetch-files.yml", fetch_cmd)
        self.assertIn("file_paths=README.md", fetch_cmd)

        exec_cmd = build_trigger_cmd("exec", "DistroBridge", "req-2", "ls -la")
        self.assertIn("remote-exec.yml", exec_cmd)
        self.assertIn("command=ls -la", exec_cmd)

        disp_cmd = build_trigger_cmd("dispatch", "MinoCraft", "req-3", "registry/payloads/req-3", "mvn test")
        self.assertIn("dispatch-bundle.yml", disp_cmd)
        self.assertIn("payload_dir=registry/payloads/req-3", disp_cmd)
        self.assertIn("test_cmd=mvn test", disp_cmd)

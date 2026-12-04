import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odp_core.fleet_ops import LeaseManager, apply_template_canary, daily_attention_queue


class FleetOpsTests(unittest.TestCase):
    def test_lease_prevents_collision_and_auto_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = LeaseManager(Path(tmp) / "leases.sqlite3")
            t0 = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

            first = mgr.acquire_lease("repo-1", "chat-a", ttl_seconds=60, now=t0)
            self.assertTrue(first["acquired"])

            blocked = mgr.acquire_lease("repo-1", "chat-b", ttl_seconds=60, now=t0 + timedelta(seconds=10))
            self.assertFalse(blocked["acquired"])
            self.assertEqual(blocked["held_by"], "chat-a")

            after_expiry = mgr.acquire_lease("repo-1", "chat-b", ttl_seconds=60, now=t0 + timedelta(seconds=61))
            self.assertTrue(after_expiry["acquired"])
            self.assertTrue(mgr.release_lease("repo-1", "chat-b"))
            self.assertEqual(mgr.list_active_leases(now=t0 + timedelta(seconds=62)), [])

    def test_canary_template_dry_run_and_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpl = Path(tmp) / "tmpl"
            tmpl.mkdir()
            (tmpl / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            repo = Path(tmp) / "repo"
            repo.mkdir()

            dry = apply_template_canary(repo, tmpl, dry_run=True)
            self.assertEqual(dry["files_to_add"], ["AGENTS.md"])
            self.assertFalse((repo / "AGENTS.md").exists())

            applied = apply_template_canary(repo, tmpl, dry_run=False)
            self.assertEqual(applied["files_to_add"], ["AGENTS.md"])
            self.assertTrue((repo / "AGENTS.md").exists())

    def test_daily_attention_queue_flags_missing_readiness(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            queue = daily_attention_queue(Path(tmp) / "missing.sqlite3", local_paths=[repo])
            self.assertEqual(queue["attention_count"], 1)
            self.assertEqual(queue["items"][0]["kind"], "local_readiness")

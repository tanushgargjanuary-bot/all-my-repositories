"""Regression tests verifying SQLite handles close cleanly on exit."""
from __future__ import annotations

import gc
import hashlib
import tempfile
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odp_core.github_discovery import BlobCache, ResponseCache
from odp_core.resource_registry import ResourceRegistry
from odp_core.security_store import SecurityStore, approval_signature, request_digest


NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
KEY = b"s" * 32


class SqliteHandleHygieneTests(unittest.TestCase):
    def _assert_no_resource_warning(self, fn) -> None:
        gc.collect()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            fn()
            gc.collect()
        db_warnings = [w for w in caught if "unclosed database" in str(w.message)]
        self.assertEqual(db_warnings, [], f"unclosed SQLite handle warnings: {db_warnings}")

    def test_security_store_closes_every_connection_and_allows_immediate_unlink(self) -> None:
        def exercise() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / "security.sqlite3"
                store = SecurityStore(db_path)
                store.put_resource("repo-1", "public", True)
                store.put_grant(
                    "task-1",
                    "agent-1",
                    {
                        "resource_ids": ["repo-1"],
                        "actions": ["merge"],
                        "automatic_actions": [],
                        "allowed_data_classes": ["public"],
                        "max_cost_units": 5,
                    },
                    NOW + timedelta(hours=1),
                    NOW,
                )
                self.assertIsNotNone(store.get_grant("task-1", NOW))
                digest = request_digest(
                    task_id="task-1",
                    actor_id="agent-1",
                    resource_id="repo-1",
                    action="merge",
                    payload={"head": "abc"},
                    cost_units=1,
                )
                expiry = NOW + timedelta(minutes=5)
                sig = approval_signature(
                    key=KEY,
                    approval_id="appr-1",
                    approver_id="owner",
                    task_id="task-1",
                    actor_id="agent-1",
                    resource_id="repo-1",
                    action="merge",
                    digest=digest,
                    expires_at=expiry,
                )
                store.issue_approval(
                    approval_id="appr-1",
                    approver_id="owner",
                    task_id="task-1",
                    actor_id="agent-1",
                    resource_id="repo-1",
                    action="merge",
                    digest=digest,
                    expires_at=expiry,
                    signature=sig,
                )
                self.assertTrue(
                    store.consume_approval(
                        approval_id="appr-1",
                        approver_id="owner",
                        task_id="task-1",
                        actor_id="agent-1",
                        resource_id="repo-1",
                        action="merge",
                        digest=digest,
                        signature=sig,
                        trusted_keys={"owner": KEY},
                        now=NOW,
                    )
                )
                store.append_audit({"event": "ok"})
                self.assertTrue(store.verify_audit_chain())
                self.assertEqual(store.audit_count(), 1)
                db_path.unlink()

        self._assert_no_resource_warning(exercise)

    def test_resource_registry_closes_every_connection_and_rolls_back_on_error(self) -> None:
        def exercise() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / "resources.sqlite3"
                registry = ResourceRegistry(db_path)
                registry.record(
                    {
                        "provider": "github",
                        "provider_id": "101",
                        "full_name": "owner/one",
                        "visibility": "public",
                        "html_url": "https://github.com/owner/one",
                        "default_branch": "main",
                        "archived": False,
                    },
                    observed_at=NOW,
                )
                with self.assertRaises(ValueError):
                    registry.record(
                        {
                            "provider": "github",
                            "provider_id": "202",
                            "full_name": "owner/one",
                            "visibility": "public",
                            "html_url": "https://github.com/owner/one",
                            "default_branch": "main",
                            "archived": False,
                        },
                        observed_at=NOW,
                    )
                self.assertEqual(len(registry.list_resources(now=NOW)), 1)
                db_path.unlink()

        self._assert_no_resource_warning(exercise)

    def test_discovery_caches_close_via_context_manager_even_on_exception(self) -> None:
        def exercise() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                http_db = Path(tmp) / "http.sqlite3"
                blob_db = Path(tmp) / "blob.sqlite3"
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    with ResponseCache(path=str(http_db)) as cache:
                        cache.put("https://api.github.com/user/repos", '"etag"', b"[]", {})
                        raise RuntimeError("boom")
                http_db.unlink()

                content = b"hello blob"
                sha = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\x00" + content).hexdigest()
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    with BlobCache(path=str(blob_db)) as blobs:
                        blobs.put(sha, content)
                        self.assertEqual(blobs.get(sha), content)
                        raise RuntimeError("boom")
                blob_db.unlink()

        self._assert_no_resource_warning(exercise)


if __name__ == "__main__":
    unittest.main()

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from odp_core.cli import main
from odp_core.github_discovery import DiscoveryError
from odp_core.provider_contracts import DiscoveryBatch, ResourceObservation
from odp_core.provider_registry import ProviderRegistry
from odp_core.portfolio_workflows import PortfolioWorkflowStore
from datetime import datetime, timezone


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



    def test_inspect_github_persists_immutable_snapshot_and_context_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.sqlite3"
            workflow = Path(tmp) / "workflow.sqlite3"
            packet = Path(tmp) / "packets" / "owner-demo.json"
            observation = ResourceObservation(
                provider="github", provider_resource_id="77", resource_type="repository",
                display_name="owner/demo", classification="internal",
                source_uri="https://github.com/owner/demo",
                canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc),
                metadata={"full_name": "owner/demo", "default_branch": "main"},
            )
            ProviderRegistry(registry).record_batch((observation,))
            revision = "a" * 40
            snapshot = {
                "schema_version": 1,
                "source_revision": revision,
                "tree_entry_count": 3,
                "file_count": 3,
                "directory_count": 1,
                "selected_files": ["README.md"],
                "files": {"README.md": {
                    "content": "# Demo", "sha": "blob1",
                    "content_hash": "sha256:demo", "source_revision": revision,
                    "redaction_labels": [], "redacted": False,
                }},
                "total_bytes_read": 6,
                "skipped_count": 0,
                "skipped_reasons": [],
                "content_incomplete": False,
                "redacted_files": [],
                "test_commands": [],
                "execution_performed": False,
                "content_redaction": "redacted",
                "limitations": ["static only"],
            }
            class FakeClient:
                def __init__(self, *args, **kwargs):
                    pass
                def default_branch_revision(self, full_name, branch):
                    self_seen.append((full_name, branch))
                    return revision
                def inspect_repository(self, full_name, resolved_revision, **kwargs):
                    self_seen.append((full_name, resolved_revision, kwargs))
                    return snapshot
            self_seen = []
            output = io.StringIO()
            with patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "test-secret"}):
                with patch("odp_core.cli.GitHubReadOnlyClient", FakeClient):
                    with redirect_stdout(output):
                        code = main([
                            "inspect-github", "owner/demo",
                            "--db", str(registry),
                            "--workflow-db", str(workflow),
                            "--packet", str(packet),
                        ])
            self.assertEqual(code, 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["source_revision"], revision)
            self.assertFalse(report["execution_performed"])
            self.assertTrue(packet.is_file())
            saved_packet = json.loads(packet.read_text(encoding="utf-8"))
            self.assertEqual(saved_packet["source_revision"], revision)
            self.assertEqual(saved_packet["permissions"], "This packet grants no resource access or write authority.")
            stored = PortfolioWorkflowStore(workflow).latest_snapshot("github", "77")
            self.assertEqual(stored["revision"], revision)
            self.assertEqual(stored["facts"]["files"]["README.md"]["content"], "# Demo")
            self.assertEqual(self_seen[0], ("owner/demo", "main"))

    def test_repos_list_show_and_context_use_persisted_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "portfolio.sqlite3"
            reg = ProviderRegistry(db)
            reg.record(ResourceObservation(
                provider="github", provider_resource_id="77", resource_type="repository",
                display_name="owner/demo", classification="public",
                source_uri="https://github.com/owner/demo", canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc), metadata={
                    "full_name": "owner/demo", "visibility": "public",
                    "default_branch": "main", "description": "demo project", "archived": False,
                }))
            output = Path(tmp) / "context.md"
            with patch("sys.stdout"):
                self.assertEqual(main(["repos-list", "--db", str(db), "--query", "demo"]), 0)
                self.assertEqual(main(["repos-show", "owner/demo", "--db", str(db)]), 0)
                self.assertEqual(main(["context", "owner/demo", "--db", str(db), "--output", str(output)]), 0)
            self.assertIn("owner/demo", output.read_text(encoding="utf-8"))


    def test_github_discovery_persists_scan_history_without_storing_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.sqlite3"
            history = Path(tmp) / "history.sqlite3"
            observation = ResourceObservation(
                provider="github", provider_resource_id="77", resource_type="repository",
                display_name="owner/demo", classification="public",
                source_uri="https://github.com/owner/demo", canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc), metadata={"full_name": "owner/demo"})
            batch = DiscoveryBatch((observation,), partial=False, warnings=())
            fake_client = type("FakeClient", (), {"last_pages": 2})()
            with patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "test-secret"}):
                with patch("odp_core.cli.GitHubReadOnlyClient", return_value=fake_client):
                    with patch("odp_core.cli.GitHubDiscoveryAdapter.discover", return_value=batch):
                        with patch("sys.stdout"):
                            code = main(["discover-github", "--db", str(registry), "--history-db", str(history)])
            self.assertEqual(code, 0)
            scans = PortfolioWorkflowStore(history).scan_history("github")
            self.assertEqual(len(scans), 1)
            self.assertEqual(scans[0]["status"], "complete")
            self.assertEqual(scans[0]["pages"], 2)
            self.assertEqual(scans[0]["discovered"], 1)
            self.assertNotIn("test-secret", scans[0]["identity"])
            with patch("sys.stdout"):
                self.assertEqual(main(["scan-history", "--db", str(history)]), 0)


    def test_failed_github_scan_is_recorded_without_replacing_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.sqlite3"
            history = Path(tmp) / "history.sqlite3"
            with patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "test-secret"}):
                with patch("odp_core.cli.GitHubReadOnlyClient", return_value=type("Client", (), {"last_pages": 1})()):
                    with patch("odp_core.cli.GitHubDiscoveryAdapter.discover",
                               side_effect=DiscoveryError("GitHub network request failed")):
                        with patch("sys.stdout"):
                            code = main([
                                "discover-github", "--db", str(registry),
                                "--history-db", str(history),
                            ])
            self.assertEqual(code, 2)
            self.assertFalse(registry.exists())
            scans = PortfolioWorkflowStore(history).scan_history("github")
            self.assertEqual(len(scans), 1)
            self.assertEqual(scans[0]["status"], "failed")
            self.assertEqual(scans[0]["error"], "GitHub network request failed")
            self.assertNotIn("test-secret", scans[0]["identity"])


    def test_proposal_publish_requires_exact_confirmation_and_uses_write_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.sqlite3"
            workflow = Path(tmp) / "workflow.sqlite3"
            observation = ResourceObservation(
                provider="github", provider_resource_id="77", resource_type="repository",
                display_name="owner/demo", classification="internal",
                source_uri="https://github.com/owner/demo",
                canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc),
                metadata={"full_name": "owner/demo", "default_branch": "main"},
            )
            ProviderRegistry(registry).record_batch((observation,))
            args = [
                "proposal-publish", "--registry-db", str(registry),
                "--workflow-db", str(workflow), "--proposal-id", "proposal-1",
                "--title", "Update demo", "--body", "Review this change.",
            ]
            with patch.dict(os.environ, {"ODP_GITHUB_WRITE_TOKEN": "write-secret"}):
                with patch("odp_core.cli.GitHubPullRequestAdapter") as publisher:
                    error = io.StringIO()
                    with redirect_stderr(error):
                        code = main(args + ["--confirm", "yes"])
                    self.assertEqual(code, 2)
                    self.assertIn("PUBLISH APPROVED PROPOSAL", error.getvalue())
                    publisher.assert_not_called()
                    publisher.return_value.publish_approved_proposal.return_value = {
                        "repository": "owner/demo", "branch": "odp/test",
                        "commit_sha": "a" * 40, "pull_request_number": 9,
                        "pull_request_url": "https://github.com/owner/demo/pull/9",
                        "draft": True, "merged": False,
                    }
                    output = io.StringIO()
                    with redirect_stdout(output):
                        code = main(args + ["--confirm", "PUBLISH APPROVED PROPOSAL"])
            self.assertEqual(code, 0)
            publisher.assert_called_once()
            publisher.assert_called_once_with(
                "write-secret", {"77": "owner/demo"},
            )
            self.assertEqual(
                json.loads(output.getvalue())["pull_request_number"], 9
            )

    def test_partial_github_scan_is_recorded_as_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.sqlite3"
            history = Path(tmp) / "history.sqlite3"
            batch = DiscoveryBatch((), partial=True, warnings=("page limit reached",))
            fake_client = type("FakeClient", (), {"last_pages": 1})()
            with patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "test-secret"}):
                with patch("odp_core.cli.GitHubReadOnlyClient", return_value=fake_client):
                    with patch("odp_core.cli.GitHubDiscoveryAdapter.discover", return_value=batch):
                        with patch("sys.stdout"):
                            code = main(["discover-github", "--db", str(registry), "--history-db", str(history)])
            self.assertEqual(code, 3)
            scans = PortfolioWorkflowStore(history).scan_history("github")
            self.assertEqual(scans[0]["status"], "partial")
            self.assertIn("page limit reached", scans[0]["warnings"])

if __name__ == "__main__":
    unittest.main()

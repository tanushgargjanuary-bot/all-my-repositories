import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from odp_core.discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from odp_core.github_discovery import DiscoveryResult
from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry, RegistryError


class FakeGitHubClient:
    def discover(self):
        return DiscoveryResult(
            (
                {
                    "provider": "github",
                    "provider_id": "123",
                    "full_name": "owner/repo",
                    "visibility": "private",
                    "default_branch": "main",
                    "archived": False,
                    "html_url": "https://github.com/owner/repo",
                    "description": "private repo",
                    "owner": "owner",
                },
            ),
            False,
            (),
        )


class ProviderRegistryTests(unittest.TestCase):
    def test_shared_github_and_local_adapters_persist_to_same_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "providers.sqlite3")
            github = GitHubDiscoveryAdapter(FakeGitHubClient()).discover()
            root = Path(tmp) / "scan"
            root.mkdir()
            (root / "note.txt").write_text("must not be read")
            local = LocalFilesystemDiscoveryAdapter(root).discover()
            for batch in (github, local):
                self.assertFalse(batch.partial)
                registry.record_batch_atomic(batch.observations)
            rows = registry.list_resources()
            self.assertEqual({row["provider"] for row in rows}, {"github", "localfs"})
            private_repo = next(row for row in rows if row["provider"] == "github")
            self.assertEqual(private_repo["classification"], "confidential")
            self.assertFalse(private_repo["enabled"])
            self.assertNotIn("must not be read", repr(rows))

    def test_stable_ids_and_observation_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "providers.sqlite3")
            now = datetime(2026, 11, 10, tzinfo=UTC)
            first = registry.record(
                ResourceObservation(
                    "test",
                    "native-1",
                    "repo",
                    "sample",
                    "internal",
                    "test://source",
                    now,
                    metadata={"count": 1},
                )
            )
            second = registry.record(
                ResourceObservation(
                    "test",
                    "native-1",
                    "repo",
                    "sample",
                    "internal",
                    "test://source",
                    now + timedelta(minutes=1),
                    metadata={"count": 2},
                )
            )
            self.assertEqual(first, second)
            self.assertEqual(len(registry.list_resources()), 1)
            self.assertEqual(registry.list_resources()[0]["metadata"], {"count": 2})

    def test_collision_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "providers.sqlite3")
            now = datetime.now(UTC)
            registry.record(
                ResourceObservation(
                    "test",
                    "one",
                    "repo",
                    "one",
                    "public",
                    "test://one",
                    now,
                    canonical_uri="test://same",
                )
            )
            with self.assertRaises(RegistryError):
                registry.record(
                    ResourceObservation(
                        "test",
                        "two",
                        "repo",
                        "two",
                        "public",
                        "test://two",
                        now,
                        canonical_uri="test://same",
                    )
                )

    def test_batch_write_is_atomic_on_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "providers.sqlite3")
            now = datetime.now(UTC)
            first = ResourceObservation(
                "test",
                "one",
                "repo",
                "one",
                "public",
                "test://one",
                now,
                canonical_uri="test://shared",
            )
            second = ResourceObservation(
                "test",
                "two",
                "repo",
                "two",
                "public",
                "test://two",
                now,
                canonical_uri="test://shared",
            )
            with self.assertRaises(RegistryError):
                registry.record_batch_atomic((first, second))
            self.assertEqual(registry.list_resources(), [])

    def test_contract_rejects_naive_time_and_non_json_metadata(self):
        with self.assertRaises(ValueError):
            ResourceObservation(
                "test", "id", "file", "name", "internal", "test://source", datetime(2026, 11, 10)
            )
        with self.assertRaises(ValueError):
            ResourceObservation(
                "test",
                "id",
                "file",
                "name",
                "internal",
                "test://source",
                datetime.now(UTC),
                metadata={"bad": object()},
            )

    def test_registry_rejects_newer_schema_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "providers.sqlite3"
            import sqlite3

            db = sqlite3.connect(path)
            db.execute("PRAGMA user_version=99")
            db.close()
            with self.assertRaises(RegistryError):
                ProviderRegistry(path)

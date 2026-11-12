"""Reusable conformance tests for the shared discovery adapter boundary."""

import tempfile
import unittest
from datetime import UTC
from pathlib import Path

from odp_core.discovery_adapters import GitHubDiscoveryAdapter, LocalFilesystemDiscoveryAdapter
from odp_core.github_discovery import DiscoveryResult
from odp_core.provider_contracts import (
    DiscoveryAdapter,
    DiscoveryBatch,
    ResourceObservation,
    validate_adapter_batch,
)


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
                    "description": "sample",
                    "owner": "owner",
                },
            ),
            False,
            (),
        )


class BrokenProviderAdapter:
    provider = "another-provider"

    def discover(self):
        return DiscoveryBatch(())


class AdapterContractTests(unittest.TestCase):
    def assert_adapter_conforms(self, adapter):
        self.assertIsInstance(adapter, DiscoveryAdapter)
        first = validate_adapter_batch(adapter, adapter.discover())
        second = validate_adapter_batch(adapter, adapter.discover())
        self.assertIsInstance(first, DiscoveryBatch)
        self.assertEqual(first.partial, second.partial)
        self.assertEqual(first.warnings, second.warnings)
        for batch in (first, second):
            ids = set()
            for observation in batch.observations:
                self.assertIsInstance(observation, ResourceObservation)
                self.assertEqual(observation.provider, adapter.provider)
                self.assertTrue(observation.provider_resource_id.strip())
                self.assertTrue(observation.resource_type.strip())
                self.assertTrue(observation.source_uri.strip())
                self.assertIn(
                    observation.classification, {"public", "internal", "confidential", "restricted"}
                )
                self.assertEqual(len(observation.payload_hash), 64)
                identity = (observation.provider, observation.provider_resource_id)
                self.assertNotIn(identity, ids)
                ids.add(identity)
                self.assertIsInstance(observation.metadata, dict)

    def test_github_adapter_conforms(self):
        self.assert_adapter_conforms(GitHubDiscoveryAdapter(FakeGitHubClient()))

    def test_local_filesystem_adapter_conforms(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            (root / "sample.txt").write_text("not read by discovery")
            self.assert_adapter_conforms(LocalFilesystemDiscoveryAdapter(root))

    def test_adapter_provider_mismatch_is_rejected(self):
        adapter = BrokenProviderAdapter()
        observation = ResourceObservation(
            "github",
            "1",
            "repo",
            "repo",
            "public",
            "https://example.test",
            __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        )
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_adapter_batch(adapter, DiscoveryBatch((observation,)))

    def test_wrong_return_type_is_rejected(self):
        class WrongAdapter:
            provider = "wrong"

            def discover(self):
                return []

        # A wrong return type is a programming error at the boundary; TypeError is correct.
        with self.assertRaisesRegex(TypeError, "must return DiscoveryBatch"):
            validate_adapter_batch(WrongAdapter(), [])

    def test_batch_rejects_duplicate_native_identity(self):
        from datetime import datetime

        item = ResourceObservation(
            "test", "same", "file", "a", "internal", "test://a", datetime.now(UTC)
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            DiscoveryBatch((item, item))

    def test_batch_rejects_inconsistent_partial_state(self):
        from datetime import datetime

        item = ResourceObservation(
            "test", "one", "file", "a", "internal", "test://a", datetime.now(UTC)
        )
        with self.assertRaisesRegex(ValueError, "partial batch"):
            DiscoveryBatch((item,), partial=True)

    def test_partial_batch_requires_non_observed_status(self):
        from datetime import datetime

        item = ResourceObservation(
            "test",
            "one",
            "file",
            "a",
            "internal",
            "test://a",
            datetime.now(UTC),
            status="partial",
        )
        batch = DiscoveryBatch((item,), partial=True)
        self.assertTrue(batch.partial)

    def test_contracts_reject_malformed_metadata_and_observation_fields(self):
        from datetime import datetime

        from odp_core.provider_contracts import utc_iso

        base = {
            "provider": "test",
            "provider_resource_id": "one",
            "resource_type": "file",
            "display_name": "item",
            "classification": "internal",
            "source_uri": "test://item",
            "observed_at": datetime.now(UTC),
        }
        for field, value in (
            ("provider", "Not Slug"),
            ("classification", "secret"),
            ("status", "unknown"),
            ("display_name", " "),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                ResourceObservation(**(base | {field: value}))
        for metadata in ({"bad": float("nan")}, {"bad": object()}, {"bad": "x" * 256_001}):
            with (
                self.subTest(metadata_type=type(metadata["bad"]).__name__),
                self.assertRaises(ValueError),
            ):
                ResourceObservation(**(base | {"metadata": metadata}))
        cyclic = {}
        cyclic["self"] = cyclic
        with self.assertRaisesRegex(ValueError, "finite, acyclic"):
            ResourceObservation(**(base | {"metadata": cyclic}))
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            utc_iso(datetime(2025, 1, 1))  # noqa: DTZ001 - naive input is the contract violation under test

    def test_batch_and_adapter_boundaries_reject_invalid_shapes(self):
        from datetime import datetime

        item = ResourceObservation(
            "test", "one", "file", "a", "internal", "test://a", datetime.now(UTC)
        )
        with self.assertRaises(TypeError):
            DiscoveryBatch([item])
        with self.assertRaises(TypeError):
            DiscoveryBatch((object(),))
        with self.assertRaises(ValueError):
            DiscoveryBatch((), warnings=("",))
        with self.assertRaises(ValueError):
            DiscoveryBatch((), warnings=("warning",) * 101)

        class InvalidProvider:
            provider = "Not Valid"

            def discover(self):
                return DiscoveryBatch(())

        with self.assertRaisesRegex(ValueError, "provider must be"):
            validate_adapter_batch(InvalidProvider(), DiscoveryBatch(()))
        with self.assertRaises(TypeError):
            validate_adapter_batch(object(), DiscoveryBatch(()))

    def test_metadata_is_detached_from_caller_input(self):
        from datetime import datetime

        metadata = {"nested": {"value": 1}}
        item = ResourceObservation(
            "test",
            "one",
            "file",
            "a",
            "internal",
            "test://a",
            datetime.now(UTC),
            metadata=metadata,
        )
        metadata["nested"]["value"] = 2
        self.assertEqual(item.metadata["nested"]["value"], 1)


if __name__ == "__main__":
    unittest.main()

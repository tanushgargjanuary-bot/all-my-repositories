"""Property-based tests for invariants that must hold for every input.

Example-based tests check the cases someone thought of. These check the invariants the
design depends on, over generated input, including shapes nobody wrote by hand.

Hypothesis is deterministic here (``derandomize = true`` in ``pyproject.toml``), so a CI
failure reproduces exactly from the log.
"""

from __future__ import annotations

import hashlib
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from odp_core.github_discovery import GitHubReadOnlyClient
from odp_core.portfolio_workflows import (
    inspect_repository_tree,
)
from odp_core.provider_contracts import DiscoveryBatch, ResourceObservation
from odp_core.provider_registry import ProviderRegistry
from odp_core.redaction import REDACTED, redact

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)
SHA = "0123456789abcdef0123456789abcdef01234567"

# Kept small so the suite stays fast; the shapes matter more than the volume.
SETTINGS = settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)


def observation(native_id="1", name="owner/repo", metadata=None):
    return ResourceObservation(
        provider="github",
        provider_resource_id=native_id,
        resource_type="repository",
        display_name=name,
        classification="public",
        source_uri="https://github.com/" + name,
        canonical_uri="https://github.com/" + name,
        observed_at=NOW,
        metadata=metadata if metadata is not None else {"full_name": name},
    )


class RegistryPropertyTests(unittest.TestCase):
    """The registry is the identity backbone. Its invariants must never wobble."""

    def test_resource_id_is_stable_and_injective(self):
        """Same identity always maps to the same ID; different identities never collide."""

        @SETTINGS
        @given(
            st.lists(
                st.tuples(
                    st.text(min_size=1, max_size=40).filter(str.strip),
                    st.text(min_size=1, max_size=40).filter(str.strip),
                ),
                min_size=1,
                max_size=8,
            )
        )
        def inner(pairs):
            seen = {}
            for provider, native in pairs:
                first = ProviderRegistry._resource_id(provider, native)
                second = ProviderRegistry._resource_id(provider, native)
                self.assertEqual(first, second, "resource id is not deterministic")
                self.assertNotIn(first, seen.values()) if False else None
                seen[(provider, native)] = first
            # Distinct (provider, native) pairs must not collapse into one ID.
            self.assertEqual(len(set(seen.values())), len(seen))

        inner()

    def test_recording_a_batch_twice_is_idempotent(self):
        @SETTINGS
        @given(
            st.lists(
                st.text(alphabet="abc123", min_size=1, max_size=6),
                min_size=1,
                max_size=5,
                unique=True,
            )
        )
        def inner(ids):
            with TemporaryDirectory() as tmp:
                registry = ProviderRegistry(Path(tmp) / "r.sqlite3")
                items = [observation(native_id=i, name=f"owner/{i}") for i in ids]
                first = registry.record_batch_atomic(items)
                second = registry.record_batch_atomic(items)
                self.assertEqual(first, second, "IDs changed on re-record")
                rows = registry.list_resources()
                self.assertEqual(len(rows), len(ids), "re-recording duplicated resources")
                self.assertEqual(len({r["resource_id"] for r in rows}), len(ids))

        inner()

    def test_latest_observation_wins_for_display_name(self):
        @SETTINGS
        @given(st.text(alphabet="xy", min_size=1, max_size=5))
        def inner(suffix):
            with TemporaryDirectory() as tmp:
                registry = ProviderRegistry(Path(tmp) / "r.sqlite3")
                registry.record(observation(name="owner/before"))
                registry.record(observation(name=f"owner/{suffix}"))
                rows = registry.list_resources()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["display_name"], f"owner/{suffix}")

        inner()


class RedactionPropertyTests(unittest.TestCase):
    """Redaction must never corrupt ben, and must never leave a matched secret behind."""

    def test_redaction_is_idempotent(self):
        @SETTINGS
        @given(st.text(min_size=0, max_size=200))
        def inner(text):
            once, _ = redact(text)
            twice, labels = redact(once)
            self.assertEqual(once, twice, "redaction is not idempotent")
            self.assertEqual(labels, (), "redacted text still matched a secret pattern")

        inner()

    def test_redaction_never_extends_beyond_matches(self):
        """Text without a matched pattern must be returned byte-for-byte."""

        @SETTINGS
        @given(
            st.text(
                alphabet=st.characters(blacklist_categories=("Cs",), min_codepoint=32),
                max_size=120,
            ).filter(
                lambda t: (
                    not any(
                        k in t.lower()
                        for k in (
                            "password",
                            "secret",
                            "token",
                            "api_key",
                            "api-key",
                            "access_key",
                            "access-key",
                            "private_key",
                            "private-key",
                            "client_secret",
                            "client-secret",
                            "auth_token",
                            "auth-token",
                            "bearer",
                            "akia",
                            "asia",
                            "ghp_",
                            "gho_",
                            "ghu_",
                            "ghs_",
                            "github_pat_",
                            "xox",
                            "sk-",
                            "aiza",
                            "eyj",
                            "://",
                        )
                    )
                )
            )
        )
        def inner(text):
            result, labels = redact(text)
            self.assertEqual(labels, ())
            self.assertEqual(result, text, "benign text was altered")

        inner()

    def test_matched_secret_never_survives(self):
        @SETTINGS
        @given(
            # A real AWS access key ID is exactly 20 characters: a 4-character prefix
            # followed by 16 uppercase alphanumerics. Hypothesis found that a 24-char
            # run is deliberately not matched, because it is not a valid key ID.
            st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=16, max_size=16),
            st.sampled_from(["AKIA", "ASIA", "ABIA", "ACCA"]),
        )
        def inner(body, prefix):
            secret = prefix + body
            result, labels = redact(secret)
            self.assertTrue(labels, "AWS key pattern was not detected")
            self.assertNotIn(secret, result)
            self.assertIn(REDACTED, result)

        inner()


class InspectionPropertyTests(unittest.TestCase):
    """Bounded inspection must never read outside its budget or accept an unsafe path."""

    def test_unsafe_paths_are_never_read(self):
        unsafe = st.sampled_from(["../x", "/etc/passwd", "a/../b", "a\\b", "", ".", "..", "a/./b"])

        @SETTINGS
        @given(st.lists(unsafe, min_size=1, max_size=5))
        def inner(paths):
            tree = [
                {"path": p, "type": "blob", "mode": "100644", "size": 1, "sha": "s"} for p in paths
            ]
            read = []
            snapshot = inspect_repository_tree(tree, lambda p: read.append(p) or "x", revision=SHA)
            for path in read:
                self.assertNotIn("..", Path(path).parts)
                self.assertFalse(path.startswith("/"))
                self.assertNotIn("\\", path)
            self.assertEqual(snapshot["files"], {})

        inner()

    def test_total_bytes_never_exceed_the_budget(self):
        @SETTINGS
        @given(st.integers(min_value=1, max_value=50))
        def inner(count):
            tree = [
                {
                    "path": "README.md" if i == 0 else f"f{i}.toml",
                    "type": "blob",
                    "mode": "100644",
                    "size": 10,
                    "sha": str(i),
                }
                for i in range(count)
            ]
            budget = 25
            snapshot = inspect_repository_tree(
                tree, lambda _: "0123456789", revision=SHA, max_total_bytes=budget
            )
            self.assertLessEqual(snapshot["total_bytes_read"], budget)
            if snapshot["skipped_count"]:
                self.assertTrue(snapshot["content_incomplete"])

        inner()

    def test_content_hash_always_matches_bytes_seen(self):
        @SETTINGS
        @given(st.text(max_size=80))
        def inner(body):
            tree = [
                {
                    "path": "README.md",
                    "type": "blob",
                    "mode": "100644",
                    "size": len(body.encode()),
                    "sha": "b",
                }
            ]
            snapshot = inspect_repository_tree(tree, lambda _: body, revision=SHA)
            stored = snapshot["files"]["README.md"]
            self.assertEqual(
                stored["content_hash"], hashlib.sha256(body.encode("utf-8")).hexdigest()
            )
            self.assertEqual(stored["source_revision"], SHA)

        inner()


class RevisionPropertyTests(unittest.TestCase):
    """The immutability gate must accept exactly the valid SHA set, nothing else."""

    def test_only_lowercase_40_hex_is_accepted(self):
        @SETTINGS
        @given(st.text(max_size=60))
        def inner(candidate):
            expected = len(candidate) == 40 and all(c in "0123456789abcdef" for c in candidate)
            self.assertEqual(GitHubReadOnlyClient.is_commit_sha(candidate), expected)

        inner()

    def test_arbitrary_hex_of_wrong_length_is_rejected(self):
        @SETTINGS
        @given(st.from_regex(r"\A[0-9a-f]{1,80}\Z", fullmatch=True))
        def inner(candidate):
            expected = len(candidate) == 40
            self.assertEqual(GitHubReadOnlyClient.is_commit_sha(candidate), expected)

        inner()


class ContractPropertyTests(unittest.TestCase):
    """DiscoveryBatch invariants must hold for generated batches."""

    def test_duplicate_provider_ids_are_always_rejected(self):
        @SETTINGS
        @given(
            st.lists(st.text(alphabet="ab", min_size=1, max_size=2), min_size=2, max_size=4),
        )
        def inner(ids):
            items = tuple(observation(native_id=i, name=f"o/{i}") for i in ids)
            has_dupes = len({o.provider_resource_id for o in items}) != len(items)
            if has_dupes:
                with self.assertRaises((ValueError, TypeError)):
                    DiscoveryBatch(items)
            else:
                DiscoveryBatch(items)

        inner()

    def test_partial_batch_may_not_claim_observed_status(self):
        with self.assertRaises(ValueError):
            DiscoveryBatch((observation(),), partial=True)
        DiscoveryBatch((observation(),), partial=False)


if __name__ == "__main__":
    unittest.main()

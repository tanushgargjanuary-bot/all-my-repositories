import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from odp_core.github_discovery import (
    MAX_RESPONSE_BYTES,
    DiscoveryError,
    GitHubReadOnlyClient,
    RateLimitError,
)
from odp_core.resource_registry import ResourceRegistry

# A full, lowercase, 40-character commit SHA. Branch names, tags and abbreviated SHAs
# must be rejected because they are not immutable references.
SHA = "0123456789abcdef0123456789abcdef01234567"


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, headers, timeout))
        return self.responses.pop(0)


class DiscoveryTests(unittest.TestCase):
    def repo(self, name="owner/repo", private=False, ident=1):
        return {
            "id": ident,
            "full_name": name,
            "private": private,
            "default_branch": "main",
            "archived": False,
            "html_url": "https://github.com/" + name,
            "description": "test",
            "owner": {"login": "owner"},
        }

    def test_registry_rejects_ephemeral_memory_database(self):
        with self.assertRaises(ValueError):
            ResourceRegistry(":memory:")

    def test_requires_token_and_explicit_allowlist(self):
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("", {"owner/repo"})
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("token", set())

    def test_only_allowlisted_repositories_are_returned(self):
        fake = FakeTransport(
            [(200, {}, json.dumps([self.repo(), self.repo("other/nope", ident=2)]).encode())]
        )
        result = GitHubReadOnlyClient("secret", {"owner/repo"}, transport=fake).discover()
        self.assertEqual(len(result.repositories), 1)
        self.assertEqual(result.repositories[0]["full_name"], "owner/repo")
        self.assertEqual(fake.calls[0][1]["Authorization"], "Bearer secret")
        self.assertEqual(fake.calls[0][0].split("/")[3], "user")

    def test_github_cli_oauth_token_gets_a_stable_nonsecret_identity_label(self):
        client = GitHubReadOnlyClient("gho_test-token-value")
        self.assertEqual(client.credential_identity(), "oauth-app|all-accessible")
        self.assertNotIn("test-token-value", client.credential_identity())

    def test_connection_status_returns_only_safe_identity_and_reported_scopes(self):
        fake = FakeTransport(
            [(200, {"X-OAuth-Scopes": "repo, read:org"}, json.dumps({"login": "owner"}).encode())]
        )
        client = GitHubReadOnlyClient("secret-token", transport=fake)
        status = client.connection_status()
        self.assertEqual(status["login"], "owner")
        self.assertEqual(status["reported_scopes"], ["repo", "read:org"])
        self.assertEqual(status["credential_identity"], "unknown-token|all-accessible")
        self.assertNotIn("secret-token", json.dumps(status))
        self.assertEqual(fake.calls[0][0], "https://api.github.com/user")

    def test_connection_status_rejects_invalid_identity(self):
        for payload in ({}, {"login": ""}, {"login": "x" * 40}, []):
            fake = FakeTransport([(200, {}, json.dumps(payload).encode())])
            with self.subTest(payload=payload), self.assertRaises(DiscoveryError):
                GitHubReadOnlyClient("secret", transport=fake).connection_status()

    def test_response_body_size_is_bounded_before_json_parsing(self):
        fake = FakeTransport([(200, {}, b"x" * (MAX_RESPONSE_BYTES + 1))])
        with self.assertRaisesRegex(DiscoveryError, "5 MB safety limit"):
            GitHubReadOnlyClient("secret", transport=fake)._get_json("https://api.github.com/user")

    def test_unfiltered_discovery_returns_all_visible_repositories(self):
        fake = FakeTransport(
            [
                (
                    200,
                    {},
                    json.dumps(
                        [self.repo(), self.repo("other/private", private=True, ident=2)]
                    ).encode(),
                )
            ]
        )
        result = GitHubReadOnlyClient("secret", None, transport=fake).discover()
        self.assertEqual(
            {r["full_name"] for r in result.repositories}, {"owner/repo", "other/private"}
        )

    def test_default_branch_revision_encodes_branch_and_validates_response(self):
        fake = FakeTransport([(200, {}, json.dumps({"sha": SHA}).encode())])
        client = GitHubReadOnlyClient("secret", transport=fake)
        self.assertEqual(client.default_branch_revision("owner/repo", "feature/branch"), SHA)
        self.assertEqual(
            fake.calls[0][0], "https://api.github.com/repos/owner/repo/commits/feature%2Fbranch"
        )
        for payload in ({}, {"sha": "not-a-commit"}, []):
            bad = GitHubReadOnlyClient(
                "secret", transport=FakeTransport([(200, {}, json.dumps(payload).encode())])
            )
            with self.subTest(payload=payload), self.assertRaises(DiscoveryError):
                bad.default_branch_revision("owner/repo", "main")
        with self.assertRaises(ValueError):
            client.default_branch_revision("bad-name", "main")

    def test_discovery_skips_malformed_entries_but_marks_inventory_partial(self):
        payload = [
            None,
            {"id": 1},
            {"full_name": "owner/missing-id", "id": True},
            {"full_name": "owner/good", "id": 8, "owner": None},
        ]
        fake = FakeTransport([(200, {}, json.dumps(payload).encode())])
        result = GitHubReadOnlyClient("secret", transport=fake).discover()
        self.assertTrue(result.partial)
        self.assertEqual([repo["full_name"] for repo in result.repositories], ["owner/good"])
        self.assertEqual(len(result.warnings), 3)
        self.assertIsNone(result.repositories[0]["owner"])

    def test_get_json_errors_and_transient_rate_limit_are_bounded(self):
        from unittest.mock import patch

        invalid = GitHubReadOnlyClient("secret", transport=FakeTransport([(200, {}, b"not-json")]))
        with self.assertRaisesRegex(DiscoveryError, "invalid JSON"):
            invalid._get_json("https://api.github.com/user/repos")
        for status in (401, 404, 500):
            client = GitHubReadOnlyClient(
                "secret", transport=FakeTransport([(status, {}, b"error")])
            )
            with self.subTest(status=status), self.assertRaises(DiscoveryError):
                client._get_json("https://api.github.com/user/repos")
        rate = FakeTransport([(429, {"Retry-After": "bad"}, b"")] * 3)
        with (
            patch("odp_core.github_discovery.time.sleep") as sleep,
            self.assertRaises(RateLimitError),
        ):
            GitHubReadOnlyClient("secret", transport=rate)._get_json(
                "https://api.github.com/user/repos"
            )
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(len(rate.calls), 3)

    def test_inspect_repository_reads_selected_files_at_fixed_revision(self):
        import base64

        tree = {
            "truncated": False,
            "tree": [
                {"path": "README.md", "type": "blob", "mode": "100644", "size": 5, "sha": "blob-1"},
                {
                    "path": "src/main.py",
                    "type": "blob",
                    "mode": "100644",
                    "size": 99,
                    "sha": "blob-2",
                },
            ],
        }
        file_payload = {
            "type": "file",
            "encoding": "base64",
            "content": base64.b64encode(b"hello").decode("ascii"),
        }
        fake = FakeTransport(
            [
                (200, {}, json.dumps(tree).encode()),
                (200, {}, json.dumps(file_payload).encode()),
            ]
        )
        result = GitHubReadOnlyClient("secret", transport=fake).inspect_repository(
            "owner/repo", SHA
        )
        self.assertEqual(result["source_revision"], SHA)
        self.assertEqual(result["files"]["README.md"]["content"], "hello")
        self.assertIn(SHA, fake.calls[1][0])
        self.assertTrue(all(call[1]["Authorization"] == "Bearer secret" for call in fake.calls))

    def test_inspection_rejects_truncated_git_tree(self):
        fake = FakeTransport([(200, {}, json.dumps({"truncated": True, "tree": []}).encode())])
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("secret", transport=fake).inspect_repository("owner/repo", SHA)

    def test_inspection_rejects_non_immutable_revisions(self):
        """A branch, tag or abbreviated SHA can resolve to different content later."""
        client = GitHubReadOnlyClient("secret", transport=FakeTransport([]))
        for revision in (
            "main",
            "HEAD",
            "refs/heads/main",
            "v1.2.3",
            "abc123",
            SHA.upper(),
            SHA[:39],
            SHA + "0",
            "",
            None,
            12345,
        ):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                client.inspect_repository("owner/repo", revision)

    def test_is_commit_sha_boundary(self):
        self.assertTrue(GitHubReadOnlyClient.is_commit_sha(SHA))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha(SHA.upper()))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha(SHA[:39]))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha(SHA + "0"))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha(None))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha(b"x"))
        self.assertFalse(GitHubReadOnlyClient.is_commit_sha("g" * 40))

    def test_pagination_link_must_be_github_api(self):
        fake = FakeTransport([(200, {"Link": '<https://evil.example/page>; rel="next"'}, b"[]")])
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("secret", {"owner/repo"}, transport=fake).discover()

    def test_page_limit_reports_partial_results(self):
        fake = FakeTransport(
            [(200, {"Link": '<https://api.github.com/user/repos?page=2>; rel="next"'}, b"[]")]
        )
        result = GitHubReadOnlyClient(
            "secret", {"owner/repo"}, transport=fake, max_pages=1
        ).discover()
        self.assertTrue(result.partial)
        self.assertTrue(result.warnings)

    def test_rate_limit_is_partial_not_false_complete(self):
        fake = FakeTransport([(429, {"Retry-After": "0"}, b"{}")] * 3)
        result = GitHubReadOnlyClient("secret", {"owner/repo"}, transport=fake).discover()
        self.assertTrue(result.partial)
        self.assertIn("rate limit", result.warnings[0])

    def test_registry_keeps_private_data_confidential_and_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = ResourceRegistry(Path(tmp) / "registry.db")
            rid = reg.record(
                {
                    "provider": "github",
                    "provider_id": "42",
                    "full_name": "owner/private",
                    "visibility": "private",
                    "html_url": "https://github.com/owner/private",
                    "default_branch": "main",
                    "archived": False,
                },
                observed_at=datetime(2026, 11, 10, tzinfo=UTC),
            )
            row = reg.list_resources(now=datetime(2026, 11, 10, 1, tzinfo=UTC))[0]
            self.assertEqual(row["resource_id"], rid)
            self.assertEqual(row["classification"], "confidential")
            self.assertFalse(row["enabled"])
            self.assertEqual(row["freshness"], "current")

    def test_registry_detects_duplicate_url_identity_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = ResourceRegistry(Path(tmp) / "registry.db")
            base = {
                "provider": "github",
                "full_name": "owner/a",
                "visibility": "public",
                "html_url": "https://github.com/owner/a",
            }
            reg.record({**base, "provider_id": "1"})
            with self.assertRaises(ValueError):
                reg.record({**base, "provider_id": "2"})

    def test_invalid_or_naive_time_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = ResourceRegistry(Path(tmp) / "registry.db")
            with self.assertRaises(ValueError):
                reg.record(
                    {
                        "provider": "github",
                        "provider_id": "1",
                        "full_name": "a/b",
                        "visibility": "public",
                        "html_url": "https://github.com/a/b",
                    },
                    observed_at=datetime(2026, 11, 10),
                )


if __name__ == "__main__":
    unittest.main()

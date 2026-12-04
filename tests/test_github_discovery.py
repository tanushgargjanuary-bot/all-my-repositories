import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from odp_core.github_discovery import GitHubReadOnlyClient, DiscoveryError, RateLimitError
from odp_core.resource_registry import ResourceRegistry


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
    def __call__(self, url, headers, timeout):
        self.calls.append((url, headers, timeout))
        return self.responses.pop(0)


class DiscoveryTests(unittest.TestCase):
    def repo(self, name="owner/repo", private=False, ident=1):
        return {"id":ident,"full_name":name,"private":private,"default_branch":"main",
                "archived":False,"html_url":"https://github.com/"+name,
                "description":"test","owner":{"login":"owner"}}

    def test_registry_rejects_ephemeral_memory_database(self):
        with self.assertRaises(ValueError):
            ResourceRegistry(":memory:")

    def test_requires_token_and_explicit_allowlist(self):
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("", {"owner/repo"})
        with self.assertRaises(ValueError):
            GitHubReadOnlyClient("token", set())

    def test_only_allowlisted_repositories_are_returned(self):
        fake=FakeTransport([(200,{},json.dumps([self.repo(),self.repo("other/nope",ident=2)]).encode())])
        result=GitHubReadOnlyClient("secret",{"owner/repo"},transport=fake).discover()
        self.assertEqual(len(result.repositories),1)
        self.assertEqual(result.repositories[0]["full_name"],"owner/repo")
        self.assertEqual(fake.calls[0][1]["Authorization"],"Bearer secret")
        self.assertEqual(fake.calls[0][0].split("/")[3],"user")

    def test_unfiltered_discovery_returns_all_visible_repositories(self):
        fake=FakeTransport([(200,{},json.dumps([self.repo(),self.repo("other/private",private=True,ident=2)]).encode())])
        result=GitHubReadOnlyClient("secret",None,transport=fake).discover()
        self.assertEqual({r["full_name"] for r in result.repositories},{"owner/repo","other/private"})



    def test_default_branch_resolves_to_full_commit_sha(self):
        sha = "a" * 40
        fake = FakeTransport([(200, {}, json.dumps({"sha": sha}).encode())])
        client = GitHubReadOnlyClient("secret", transport=fake)
        self.assertEqual(client.default_branch_revision("owner/repo", "main"), sha)
        self.assertIn("/repos/owner/repo/commits/main", fake.calls[0][0])

    def test_default_branch_rejects_non_sha_response(self):
        fake = FakeTransport([(200, {}, json.dumps({"sha": "not-a-sha"}).encode())])
        client = GitHubReadOnlyClient("secret", transport=fake)
        with self.assertRaises(DiscoveryError):
            client.default_branch_revision("owner/repo", "main")

    def test_inspect_repository_reads_selected_files_at_fixed_revision(self):
        import base64
        tree = {"truncated": False, "tree": [
            {"path": "README.md", "type": "blob", "mode": "100644", "size": 5, "sha": "blob-1"},
            {"path": "src/main.py", "type": "blob", "mode": "100644", "size": 99, "sha": "blob-2"},
        ]}
        file_payload = {"type": "file", "encoding": "base64",
                        "content": base64.b64encode(b"hello").decode("ascii")}
        fake = FakeTransport([
            (200, {}, json.dumps(tree).encode()),
            (200, {}, json.dumps(file_payload).encode()),
        ])
        result = GitHubReadOnlyClient("secret", transport=fake).inspect_repository(
            "owner/repo", "commit-sha")
        self.assertEqual(result["source_revision"], "commit-sha")
        self.assertEqual(result["files"]["README.md"]["content"], "hello")
        self.assertIn("commit-sha", fake.calls[1][0])
        self.assertTrue(all(call[1]["Authorization"] == "Bearer secret" for call in fake.calls))

    def test_inspection_rejects_truncated_git_tree(self):
        fake = FakeTransport([(200, {}, json.dumps({"truncated": True, "tree": []}).encode())])
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("secret", transport=fake).inspect_repository(
                "owner/repo", "commit-sha")

    def test_pagination_link_must_be_github_api(self):
        fake=FakeTransport([(200,{"Link":'<https://evil.example/page>; rel="next"'},b"[]")])
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("secret",{"owner/repo"},transport=fake).discover()

    def test_page_limit_reports_partial_results(self):
        fake=FakeTransport([(200,{"Link":'<https://api.github.com/user/repos?page=2>; rel="next"'},b"[]")])
        result=GitHubReadOnlyClient("secret",{"owner/repo"},transport=fake,max_pages=1).discover()
        self.assertTrue(result.partial)
        self.assertTrue(result.warnings)

    def test_rate_limit_is_partial_not_false_complete(self):
        fake=FakeTransport([(429,{"Retry-After":"0"},b"{}")]*3)
        result=GitHubReadOnlyClient("secret",{"owner/repo"},transport=fake).discover()
        self.assertTrue(result.partial)
        self.assertIn("rate limit",result.warnings[0])

    def test_registry_keeps_private_data_confidential_and_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg=ResourceRegistry(Path(tmp)/"registry.db")
            rid=reg.record({"provider":"github","provider_id":"42","full_name":"owner/private",
                "visibility":"private","html_url":"https://github.com/owner/private",
                "default_branch":"main","archived":False},observed_at=datetime(2026,11,10,tzinfo=timezone.utc))
            row=reg.list_resources(now=datetime(2026,11,10,1,tzinfo=timezone.utc))[0]
            self.assertEqual(row["resource_id"],rid)
            self.assertEqual(row["classification"],"confidential")
            self.assertFalse(row["enabled"])
            self.assertEqual(row["freshness"],"current")

    def test_registry_detects_duplicate_url_identity_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg=ResourceRegistry(Path(tmp)/"registry.db")
            base={"provider":"github","full_name":"owner/a","visibility":"public",
                  "html_url":"https://github.com/owner/a"}
            reg.record({**base,"provider_id":"1"})
            with self.assertRaises(ValueError):
                reg.record({**base,"provider_id":"2"})

    def test_invalid_or_naive_time_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg=ResourceRegistry(Path(tmp)/"registry.db")
            with self.assertRaises(ValueError):
                reg.record({"provider":"github","provider_id":"1","full_name":"a/b",
                    "visibility":"public","html_url":"https://github.com/a/b"},
                    observed_at=datetime(2026,11,10))


if __name__ == "__main__":
    unittest.main()

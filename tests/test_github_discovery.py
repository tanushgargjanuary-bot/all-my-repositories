import io
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError

from odp_core.github_discovery import (
    MAX_RESPONSE_BYTES,
    DiscoveryError,
    GitHubPermissionError,
    GitHubReadOnlyClient,
    RateLimitError,
    TransientDiscoveryError,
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

    @staticmethod
    def protection_payload(*, approvals=2, checks=("CI",), admins=True, force=False, delete=False):
        return {
            "required_status_checks": {"contexts": list(checks), "checks": []},
            "required_pull_request_reviews": {
                "required_approving_review_count": approvals,
            },
            "enforce_admins": {"enabled": admins},
            "allow_force_pushes": {"enabled": force},
            "allow_deletions": {"enabled": delete},
        }

    def test_default_branch_protection_passes_only_with_all_safety_rules(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (200, {}, json.dumps(self.protection_payload()).encode()),
                (200, {}, b"[]"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "ready")
        self.assertEqual(report["requirements"]["required_approval_count"], 2)
        self.assertEqual(report["requirements"]["required_status_check_count"], 1)
        self.assertFalse(report["write_operations_enabled"])
        self.assertNotIn("secret", json.dumps(report))
        self.assertEqual(
            [call[0] for call in fake.calls],
            [
                "https://api.github.com/repos/owner/repo",
                "https://api.github.com/repos/owner/repo/branches/main",
                "https://api.github.com/repos/owner/repo/branches/main/protection",
                "https://api.github.com/repos/owner/repo/rules/branches/main",
            ],
        )
        self.assertTrue(all(call[1]["Authorization"] == "Bearer secret" for call in fake.calls))

    def test_absent_or_malformed_protection_fields_do_not_pass(self):
        protection = {
            "required_status_checks": None,
            "required_pull_request_reviews": None,
            "enforce_admins": None,
            "allow_force_pushes": {"enabled": "false"},
            "allow_deletions": {},
        }
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (200, {}, json.dumps(protection).encode()),
                (200, {}, b"[]"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "blocked")
        self.assertEqual(report["requirements"]["required_approval_count"], 0)
        self.assertEqual(report["requirements"]["required_status_check_count"], 0)
        self.assertFalse(report["requirements"]["administrators_enforced"])
        self.assertFalse(report["requirements"]["force_pushes_blocked"])
        self.assertFalse(report["requirements"]["deletions_blocked"])

    def test_default_branch_protection_fails_closed_for_missing_rules(self):
        for payload, reason in (
            (self.protection_payload(approvals=0), "review"),
            (self.protection_payload(checks=()), "status check"),
            (self.protection_payload(admins=False), "administrators"),
            (self.protection_payload(force=True), "force pushes"),
            (self.protection_payload(delete=True), "deletion"),
        ):
            fake = FakeTransport(
                [
                    (200, {}, json.dumps({"default_branch": "main"}).encode()),
                    (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                    (200, {}, json.dumps(payload).encode()),
                    (200, {}, b"[]"),
                ]
            )
            report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
                "owner/repo"
            )
            with self.subTest(reason=reason):
                self.assertEqual(report["preflight"], "blocked")
                self.assertTrue(any(reason in item for item in report["blocking_reasons"]))
                self.assertFalse(report["write_operations_enabled"])

    def test_default_branch_with_no_protection_is_blocked(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": False}).encode()),
                (404, {}, b"{}"),
                (200, {}, b"[]"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "blocked")
        self.assertIn("no visible classic protection", report["blocking_reasons"][0])

    def test_default_branch_protection_is_unverified_when_permissions_are_missing(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (403, {}, b"{}"),
                (403, {}, b"{}"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "unverified")
        self.assertEqual(report["classic_protection_access"], "denied")
        self.assertFalse(report["write_operations_enabled"])

    def test_ruleset_only_protection_is_reported_but_not_claimed_as_verified(self):
        rules = [{"type": "pull_request"}, {"type": "required_status_checks"}]
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (404, {}, b"{}"),
                (200, {}, json.dumps(rules).encode()),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "unverified")
        self.assertEqual(report["ruleset_rule_types"], ["pull_request", "required_status_checks"])
        self.assertFalse(report["write_operations_enabled"])

    def test_branch_protection_rejects_invalid_repository_before_network_access(self):
        fake = FakeTransport([])
        client = GitHubReadOnlyClient("secret", transport=fake)
        with self.assertRaises(ValueError):
            client.check_default_branch_protection("owner/repo/extra")
        self.assertEqual(fake.calls, [])

    def test_branch_protection_rejects_malformed_repository_and_branch_responses(self):
        cases = (
            ([[]], "invalid repository response"),
            ([{"default_branch": ""}], "invalid default branch name"),
            ([{"default_branch": "x" * 256}], "invalid default branch name"),
            ([{"default_branch": "bad\nbranch"}], "invalid default branch name"),
            ([{"default_branch": "main"}, []], "invalid default-branch protection metadata"),
            (
                [{"default_branch": "main"}, {"name": "main", "protected": "yes"}],
                "invalid default-branch protection metadata",
            ),
        )
        for payloads, message in cases:
            responses = [(200, {}, json.dumps(payload).encode()) for payload in payloads]
            fake = FakeTransport(responses)
            with self.subTest(message=message), self.assertRaisesRegex(DiscoveryError, message):
                GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
                    "owner/repo"
                )

    def test_ruleset_and_classic_response_shapes_fail_closed(self):
        prefix = [
            (200, {}, json.dumps({"default_branch": "main"}).encode()),
            (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
        ]
        for classic, rules, message in (
            (self.protection_payload(), [{"missing_type": "x"}], "invalid branch-ruleset data"),
            (self.protection_payload(), {}, "invalid branch-ruleset data"),
            ([], [], "invalid classic branch-protection data"),
            (
                self.protection_payload() | {"required_status_checks": "required"},
                [],
                "malformed required-status-check settings",
            ),
            (
                self.protection_payload() | {"required_status_checks": {"contexts": "CI"}},
                [],
                "malformed required-status-check settings",
            ),
            (
                self.protection_payload() | {"required_status_checks": {"contexts": ""}},
                [],
                "malformed required-status-check settings",
            ),
            (
                self.protection_payload()
                | {"required_status_checks": {"checks": ["not-a-check-object"]}},
                [],
                "malformed required-status-check settings",
            ),
            (
                self.protection_payload() | {"required_pull_request_reviews": "required"},
                [],
                "malformed required-review settings",
            ),
            (
                self.protection_payload()
                | {"required_pull_request_reviews": {"required_approving_review_count": True}},
                [],
                "malformed required-review settings",
            ),
        ):
            fake = FakeTransport(
                [
                    *prefix,
                    (200, {}, json.dumps(classic).encode()),
                    (200, {}, json.dumps(rules).encode()),
                ]
            )
            with self.subTest(message=message), self.assertRaisesRegex(DiscoveryError, message):
                GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
                    "owner/repo"
                )

    def test_unavailable_protection_and_ruleset_details_remain_unverified(self):
        cases = (
            ((404, {}, b"{}"), (404, {}, b"{}"), False, "blocked"),
            ((404, {}, b"{}"), (403, {}, b"{}"), False, "unverified"),
            ((403, {}, b"{}"), (200, {}, b"[]"), True, "unverified"),
        )
        for classic_response, rules_response, protected, expected in cases:
            fake = FakeTransport(
                [
                    (200, {}, json.dumps({"default_branch": "main"}).encode()),
                    (200, {}, json.dumps({"name": "main", "protected": protected}).encode()),
                    classic_response,
                    rules_response,
                ]
            )
            report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
                "owner/repo"
            )
            with self.subTest(classic=classic_response[0], rules=rules_response[0]):
                self.assertEqual(report["preflight"], expected)
                self.assertFalse(report["write_operations_enabled"])

    def test_classic_protection_can_pass_when_ruleset_listing_is_denied(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (200, {}, json.dumps(self.protection_payload()).encode()),
                (403, {}, b"{}"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "ready")
        self.assertEqual(report["ruleset_visibility"], "denied")
        self.assertIn("rulesets could not be inspected", report["ruleset_note"])

    def test_ruleset_only_preflight_does_not_claim_write_readiness(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": True}).encode()),
                (404, {}, b"{}"),
                (200, {}, json.dumps([{"type": "pull_request"}]).encode()),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "unverified")
        self.assertIn("verify ruleset bypass actors", report["blocking_reasons"][0])

    def test_classic_protection_metadata_must_agree_with_branch_metadata(self):
        fake = FakeTransport(
            [
                (200, {}, json.dumps({"default_branch": "main"}).encode()),
                (200, {}, json.dumps({"name": "main", "protected": False}).encode()),
                (200, {}, json.dumps(self.protection_payload()).encode()),
                (200, {}, b"[]"),
            ]
        )
        report = GitHubReadOnlyClient("secret", transport=fake).check_default_branch_protection(
            "owner/repo"
        )
        self.assertEqual(report["preflight"], "unverified")
        self.assertIn("refusing to infer a safe state", report["blocking_reasons"][0])

    def test_response_body_is_bounded_before_json_parsing(self):
        fake = FakeTransport([(200, {}, b"x" * (MAX_RESPONSE_BYTES + 1))])
        with self.assertRaisesRegex(DiscoveryError, "5 MB safety limit"):
            GitHubReadOnlyClient("secret", transport=fake)._get_json("https://api.github.com/user")

    def test_http_get_bounds_responses_and_normalizes_network_errors(self):
        client = GitHubReadOnlyClient("secret")
        url = "https://api.github.com/user"
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {"X-Test": "ok"}
        response.read.return_value = b"{}"
        client._open = MagicMock(return_value=response)
        status, headers, body = client._http_get(url, {}, 5)
        self.assertEqual((status, headers, body), (200, {"X-Test": "ok"}, b"{}"))
        self.assertEqual(client._open.call_args.args[0].get_method(), "GET")
        self.assertEqual(client._open.call_args.args[1], 5)

        response.read.return_value = b"x" * (MAX_RESPONSE_BYTES + 1)
        with self.assertRaisesRegex(DiscoveryError, "5 MB safety limit"):
            client._http_get(url, {}, 5)

        http_error = HTTPError(url, 403, "forbidden", {"X-Test": "no"}, io.BytesIO(b"{}"))
        client._open = MagicMock(side_effect=http_error)
        status, headers, body = client._http_get(url, {}, 5)
        self.assertEqual((status, headers, body), (403, {"X-Test": "no"}, b"{}"))

        large_error = HTTPError(
            url,
            500,
            "large",
            {},
            io.BytesIO(b"x" * (MAX_RESPONSE_BYTES + 1)),
        )
        client._open = MagicMock(side_effect=large_error)
        with self.assertRaisesRegex(DiscoveryError, "5 MB safety limit"):
            client._http_get(url, {}, 5)

        # Transient transport failures are marked retryable rather than fatal.
        client._open = MagicMock(side_effect=URLError("offline"))
        with self.assertRaisesRegex(TransientDiscoveryError, "network request failed"):
            client._http_get(url, {}, 5)
        client._open = MagicMock(side_effect=TimeoutError("slow"))
        with self.assertRaises(TransientDiscoveryError):
            client._http_get(url, {}, 5)

    def test_redirects_are_never_followed(self):
        """A 3xx must not be chased: urllib re-sends Authorization to the new host."""
        redirect = HTTPError(
            "https://api.github.com/user",
            302,
            "Found",
            {"Location": "https://attacker.example/steal"},
            io.BytesIO(b""),
        )
        transport = FakeTransport([(302, {"Location": "https://attacker.example/steal"}, b"")])
        client = GitHubReadOnlyClient("secret", transport=transport)
        with self.assertRaisesRegex(DiscoveryError, "HTTP 302"):
            client._get_json("https://api.github.com/user")
        self.assertEqual(len(transport.calls), 1, "a redirect must not trigger a second call")

        # The opener that performs real requests refuses instead of redirecting.
        client._open = MagicMock(side_effect=redirect)
        status, _, _ = client._http_get("https://api.github.com/user", {}, 5)
        self.assertEqual(status, 302)

        # And a non-GitHub URL is refused before any request is attempted.
        with self.assertRaisesRegex(DiscoveryError, "non-GitHub"):
            client._get_json("https://attacker.example/user")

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
        invalid = GitHubReadOnlyClient("secret", transport=FakeTransport([(200, {}, b"not-json")]))
        with self.assertRaisesRegex(DiscoveryError, "invalid JSON"):
            invalid._get_json("https://api.github.com/user/repos")
        # Per-request errors that must not be retried: one transport call each.
        for status in (401, 404):
            client = GitHubReadOnlyClient(
                "secret", transport=FakeTransport([(status, {}, b"error")])
            )
            with self.subTest(status=status), self.assertRaises(DiscoveryError):
                client._get_json("https://api.github.com/user/repos")
            self.assertEqual(len(client._transport.calls), 1)
        rate = FakeTransport([(429, {"Retry-After": "bad"}, b"")] * 3)
        with self.assertRaises(RateLimitError):
            GitHubReadOnlyClient("secret", transport=rate, sleep=lambda _: None)._get_json(
                "https://api.github.com/user/repos"
            )
        self.assertEqual(len(rate.calls), 3)

    def test_server_errors_are_retried_with_bounded_backoff(self):
        delays = []
        server_error = FakeTransport([(500, {}, b"boom"), (500, {}, b"boom"), (200, {}, b"[]")])
        client = GitHubReadOnlyClient("secret", transport=server_error, sleep=delays.append)
        self.assertEqual(client._get_json("https://api.github.com/user/repos")[0], [])
        self.assertEqual(len(server_error.calls), 3)
        self.assertEqual(delays, [1.0, 2.0])
        # Retries are bounded: a permanently failing endpoint gives up.
        always = FakeTransport([(503, {}, b"down")] * 3)
        with self.assertRaises(TransientDiscoveryError):
            GitHubReadOnlyClient("secret", transport=always, sleep=lambda _: None)._get_json(
                "https://api.github.com/user/repos"
            )
        self.assertEqual(len(always.calls), 3)

    def test_secondary_rate_limit_403_is_retried_not_reported_as_denied(self):
        delays = []
        transport = FakeTransport(
            [
                (403, {"Retry-After": "2", "X-RateLimit-Remaining": "42"}, b"slow down"),
                (200, {}, b"[]"),
            ]
        )
        client = GitHubReadOnlyClient("secret", transport=transport, sleep=delays.append)
        self.assertEqual(client._get_json("https://api.github.com/user/repos")[0], [])
        self.assertEqual(delays, [2.0])
        # A 403 without Retry-After and with quota left is a real permission denial.
        denied = GitHubReadOnlyClient(
            "secret",
            transport=FakeTransport([(403, {"X-RateLimit-Remaining": "42"}, b"forbidden")]),
        )
        with self.assertRaises(GitHubPermissionError):
            denied._get_json("https://api.github.com/user/repos")

    def test_authenticated_login_with_control_characters_is_rejected(self):
        for login in ("bad\nlogin", "tab\there", "nul\x00byte", "del\x7fchar"):
            body = b'{"login": "' + login.encode() + b'"}'
            client = GitHubReadOnlyClient("secret", transport=FakeTransport([(200, {}, body)]))
            with self.subTest(login=login), self.assertRaises(DiscoveryError):
                client.connection_status()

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

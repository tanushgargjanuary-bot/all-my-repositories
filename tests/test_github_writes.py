import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

from odp_core.github_writes import GitHubPullRequestAdapter
from odp_core.portfolio_workflows import (
    PortfolioWorkflowStore, RevisionConflict, ScopeDenied,
)


BASE = "a" * 40


class FakeGitHub:
    def __init__(self, current=BASE):
        self.current = current
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        payload = json.loads(body.decode("utf-8")) if body else None
        self.calls.append((method, url, dict(headers), payload))
        if method == "GET" and url.endswith("/repos/acme/demo"):
            result = {"default_branch": "main"}
        elif method == "GET" and url.endswith("/git/ref/heads/main"):
            result = {"object": {"sha": self.current}}
        elif method == "GET" and url.endswith(f"/git/commits/{BASE}"):
            result = {"tree": {"sha": "b" * 40}}
        elif method == "POST" and url.endswith("/git/blobs"):
            result = {"sha": "c" * 40}
        elif method == "POST" and url.endswith("/git/trees"):
            result = {"sha": "d" * 40}
        elif method == "POST" and url.endswith("/git/commits"):
            result = {"sha": "e" * 40}
        elif method == "POST" and url.endswith("/git/refs"):
            result = {"ref": payload["ref"]}
        elif method == "POST" and url.endswith("/pulls"):
            result = {
                "number": 12, "html_url": "https://github.com/acme/demo/pull/12",
                "draft": payload["draft"],
            }
        else:
            raise AssertionError(f"unexpected GitHub request: {method} {url}")
        return (201 if method == "POST" else 200), json.dumps(result).encode("utf-8")


class GitHubPublisherTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioWorkflowStore(Path(self.tmp.name) / "workflow.sqlite3")
        self.store.grant_access(
            agent_id="agent", resource_id="repo-1",
            actions=("local_analysis", "create_draft", "modify_external"),
            data_classes=("internal",),
            expires_at=self.now + timedelta(hours=1), owner_id="owner", now=self.now,
        )
        self.task_id = self.store.create_task(
            owner_id="owner", agent_id="agent", objective="Improve acme/demo",
            targets={"repo-1": BASE}, acceptance_criteria=("CI passes",),
            budget=100, deadline=self.now + timedelta(minutes=30), now=self.now,
        )
        self.proposal_id, self.digest = self.store.submit_proposal(
            task_id=self.task_id, agent_id="agent", resource_id="repo-1",
            base_revision=BASE, patch={"src/example.py": "value = 1\n"}, now=self.now,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def adapter(self, fake):
        return GitHubPullRequestAdapter(
            "write-token", {"repo-1": "acme/demo"}, transport=fake,
        )

    def test_approved_proposal_creates_commit_branch_and_draft_pr(self):
        self.store.approve_proposal(
            proposal_id=self.proposal_id, owner_id="owner",
            expected_digest=self.digest, now=self.now,
        )
        fake = FakeGitHub()
        result = self.adapter(fake).publish_approved_proposal(
            self.store, self.proposal_id,
            title="Improve example", body="Automated proposal; owner-approved.",
        )
        self.assertEqual(result["status"], "applied")
        published = result["result"]
        self.assertEqual(published["commit_sha"], "e" * 40)
        self.assertEqual(published["pull_request_number"], 12)
        self.assertEqual(published["pull_request_url"], "https://github.com/acme/demo/pull/12")
        self.assertTrue(published["draft"])
        self.assertFalse(published["merged"])
        self.assertEqual(self.store._proposal_status(self.proposal_id), "applied")
        self.assertEqual(
            fake.calls[-2][3]["ref"].split("/")[-1], published["branch"].split("/")[-1],
        )
        self.assertEqual(fake.calls[-1][3]["base"], "main")
        self.assertEqual(fake.calls[-1][3]["draft"], True)
        self.assertEqual(fake.calls[-3][3]["parents"], [BASE])
        self.assertTrue(all(call[2]["Authorization"] == "Bearer write-token" for call in fake.calls))
        self.assertNotIn("write-token", json.dumps(result))

    def test_unapproved_proposal_cannot_publish(self):
        fake = FakeGitHub()
        with self.assertRaises(ScopeDenied):
            self.adapter(fake).publish_approved_proposal(
                self.store, self.proposal_id, title="Denied", body="Not approved",
            )
        self.assertEqual(fake.calls, [])

    def test_moved_default_branch_blocks_publication_before_any_write(self):
        self.store.approve_proposal(
            proposal_id=self.proposal_id, owner_id="owner",
            expected_digest=self.digest, now=self.now,
        )
        fake = FakeGitHub(current="f" * 40)
        with self.assertRaises(RevisionConflict):
            self.adapter(fake).publish_approved_proposal(
                self.store, self.proposal_id, title="Stale", body="Must be regenerated",
            )
        self.assertEqual(self.store._proposal_status(self.proposal_id), "conflict")
        self.assertFalse(any(call[0] == "POST" for call in fake.calls))


    def test_publisher_refuses_non_draft_pull_requests(self):
        fake = FakeGitHub()
        with self.assertRaises(ValueError):
            self.adapter(fake).apply(
                "repo-1", BASE, {"src/example.py": "value = 2\n"},
                title="No direct publication", body="Draft only", draft=False,
            )
        self.assertEqual(fake.calls, [])

    def test_unsafe_patch_path_is_rejected_before_network_access(self):
        fake = FakeGitHub()
        adapter = self.adapter(fake)
        with self.assertRaises(ValueError):
            adapter.apply("repo-1", BASE, {"../escape.py": "bad"},
                          title="Unsafe", body="No")
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()

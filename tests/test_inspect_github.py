"""Tests for the bounded, immutable-revision inspect-github workflow.

Only the HTTP transport is replaced. No network access occurs and no repository code
is executed.
"""

import base64
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import main
from odp_core.github_discovery import DiscoveryError, GitHubReadOnlyClient
from odp_core.portfolio_workflows import PortfolioWorkflowStore, inspect_repository_tree

FULL_NAME = "acme/api"
SHA = "a" * 40


def tree_blob(path, sha, size=10, mode="100644"):
    return {"path": path, "type": "blob", "mode": mode, "sha": sha, "size": size}


def contents_payload(text, path):
    return {
        "type": "file",
        "encoding": "base64",
        "path": path,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
    }


class FakeTransport:
    """Routes requests by URL substring and records every call."""

    def __init__(self, routes, default=None):
        self.routes = routes
        self.default = default
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        for fragment, response in self.routes.items():
            if fragment in url:
                return response() if callable(response) else response
        if self.default is not None:
            return self.default() if callable(self.default) else self.default
        raise AssertionError("unexpected request: " + url)


def ok(payload):
    return (200, {}, json.dumps(payload).encode("utf-8"))


class InspectGithubTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.registry = self.base / "registry.sqlite3"
        self.workflow = self.base / "workflows.sqlite3"
        self.packet = self.base / "packets" / "acme-api.json"
        self.env = patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "ghp_inspect_secret"}, clear=False)
        self.env.start()
        self._seed_inventory()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _seed_inventory(self):
        """Seed the registry so inspect-github can resolve the repository."""
        transport = FakeTransport(
            {
                "/user/repos": lambda: ok(
                    [
                        {
                            "id": 501,
                            "full_name": FULL_NAME,
                            "private": True,
                            "default_branch": "main",
                            "archived": False,
                            "html_url": "https://github.com/" + FULL_NAME,
                            "description": "the api",
                            "owner": {"login": "acme"},
                        }
                    ]
                ),
            }
        )
        self._run(
            ["discover-github", "--db", str(self.registry), "--workflow-db", str(self.workflow)],
            transport,
        )
        self.assertTrue(self.registry.exists())

    def _run(self, argv, transport):
        out, err = io_pair()
        orig = GitHubReadOnlyClient.__init__

        def patched(self_, token, allow=None, **kw):
            kw["transport"] = transport
            orig(self_, token, allow, **kw)

        with (
            patch.object(GitHubReadOnlyClient, "__init__", patched),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def route_success(self, extra_routes=None):
        routes = {
            "/git/trees/": lambda: ok(
                {
                    "tree": [
                        tree_blob("README.md", "b1", 12),
                        tree_blob("pyproject.toml", "b2", 40),
                        tree_blob(".github/workflows/ci.yml", "b3", 60),
                        tree_blob("src/main.py", "b4", 90),
                        tree_blob("link", "b5", 7, mode="120000"),
                    ],
                    "truncated": False,
                }
            ),
            "/contents/README.md": lambda: ok(contents_payload("# API\n", "README.md")),
            "/contents/pyproject.toml": lambda: ok(
                contents_payload(
                    "[project]\nname='api'\n[project.optional-dependencies]\n", "pyproject.toml"
                )
            ),
            "/contents/.github/workflows/ci.yml": lambda: ok(
                contents_payload("jobs:\n  test:\n    steps:\n      - run: pytest -q\n", "ci.yml")
            ),
            "/commits/main": lambda: ok({"sha": SHA}),
        }
        routes.update(extra_routes or {})
        return FakeTransport(routes)

    # ---------- happy path ----------

    def test_inspect_pins_default_branch_to_one_commit_sha(self):
        transport = self.route_success()
        code, out, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["source_revision"], SHA)
        self.assertEqual(report["revision_source"], "default-branch-tip")
        self.assertFalse(report["execution_performed"])
        # The branch was resolved to a SHA before any tree read.
        self.assertTrue(any("/commits/main" in c for c in transport.calls))
        tree_calls = [c for c in transport.calls if "/git/trees/" in c]
        self.assertTrue(tree_calls)
        self.assertIn(SHA, tree_calls[0])
        self.assertNotIn("/git/trees/main", tree_calls[0])

    def test_tree_inspection_rejects_bounds_and_skips_unsafe_or_unsupported_entries(self):
        from odp_core.portfolio_workflows import WorkflowError

        with self.assertRaises(ValueError):
            inspect_repository_tree([], lambda _path: "", revision="", max_entries=1)
        with self.assertRaises(ValueError):
            inspect_repository_tree([], lambda _path: "", revision=SHA, max_entries=0)
        with self.assertRaises(WorkflowError):
            inspect_repository_tree([{}, {}], lambda _path: "", revision=SHA, max_entries=1)
        entries = [
            {"path": "", "type": "blob"},
            {"path": "/absolute", "type": "blob"},
            {"path": "../escape", "type": "blob"},
            {"path": "bad\\name", "type": "blob"},
            {"path": "src", "type": "tree"},
            tree_blob("link", "link-sha", mode="120000"),
            tree_blob("module", "module-sha", mode="160000"),
            {"path": "bad-size", "type": "blob", "mode": "100644", "size": True},
            {"path": "negative", "type": "blob", "mode": "100644", "size": -1},
            {"path": "unknown", "type": "commit", "mode": "100644", "size": 1},
            tree_blob("README.md", "readme", size=100),
        ]
        packet = inspect_repository_tree(
            entries, lambda _path: "x" * 11, revision=SHA, max_file_bytes=10
        )
        self.assertTrue(packet["content_incomplete"])
        self.assertEqual(packet["files"], {})
        self.assertEqual(packet["directory_count"], 1)
        self.assertGreaterEqual(packet["skipped_count"], 10)

    def test_tree_inspection_validates_returned_content_and_total_byte_budget(self):
        entries = [
            tree_blob("README.md", "readme", size=1),
            tree_blob(".env.production", "env", size=1),
        ]
        packet = inspect_repository_tree(entries, lambda _path: b"not-text", revision=SHA)
        self.assertTrue(packet["content_incomplete"])
        self.assertEqual(packet["files"], {})
        packet = inspect_repository_tree(
            entries, lambda path: "x" * 6, revision=SHA, max_file_bytes=10, max_total_bytes=10
        )
        self.assertTrue(packet["content_incomplete"])
        self.assertEqual(packet["total_bytes_read"], 6)
        self.assertEqual(len(packet["files"]), 1)

    def test_symlink_entries_are_excluded_from_selection(self):
        transport = self.route_success()
        _, out, _ = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        report = json.loads(out)
        self.assertNotIn("link", report["selected_files"])
        self.assertIn("README.md", report["selected_files"])
        # No request for symlink content was issued.
        self.assertFalse(any("/contents/link" in c for c in transport.calls))

    def test_declared_test_commands_are_evidence_not_execution(self):
        transport = self.route_success()
        _, out, _ = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        report = json.loads(out)
        self.assertTrue(any("pytest" in c for c in report["declared_test_commands"]))
        self.assertFalse(report["execution_performed"])

    def test_packet_is_written_with_revision_evidence_and_no_authority(self):
        transport = self.route_success()
        code, _out, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
                "--packet",
                str(self.packet),
            ],
            transport,
        )
        self.assertEqual(code, 0, err)
        self.assertTrue(self.packet.exists())
        packet = json.loads(self.packet.read_text(encoding="utf-8"))
        self.assertEqual(packet["source_revision"], SHA)
        self.assertEqual(packet["repository"], FULL_NAME)
        self.assertIn("no resource access", packet["permissions"])
        self.assertTrue(all(e["revision"] == SHA for e in packet["evidence"]))
        self.assertIn("Whether declared test commands actually pass", packet["unknowns"])
        self.assertTrue(packet["repository_instructions"]["readme_present"])

    def test_snapshot_is_persisted_and_idempotent_per_revision(self):
        first = self.route_success()
        self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            first,
        )
        second = self.route_success()
        code, out, _ = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            second,
        )
        self.assertEqual(code, 0)
        store = PortfolioWorkflowStore(self.workflow)
        latest = store.latest_snapshot("github", "501")
        self.assertIsNotNone(latest)
        self.assertEqual(latest["revision"], SHA)
        self.assertEqual(latest["snapshot_id"], json.loads(out)["snapshot_id"])

    def test_explicit_revision_skips_branch_resolution(self):
        transport = self.route_success()
        code, _, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
                "--revision",
                "b" * 40,
            ],
            transport,
        )
        self.assertEqual(code, 0, err)
        self.assertFalse(any("/commits/" in c for c in transport.calls))

    # ---------- failure and security paths ----------

    def test_truncated_tree_is_rejected_not_partially_indexed(self):
        transport = FakeTransport(
            {
                "/commits/main": lambda: ok({"sha": SHA}),
                "/git/trees/": lambda: ok({"tree": [], "truncated": True}),
            }
        )
        code, _, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        self.assertEqual(code, 2)
        self.assertIn("truncated", err)
        # Nothing was persisted from an incomplete tree.
        store = PortfolioWorkflowStore(self.workflow)
        self.assertIsNone(store.latest_snapshot("github", "501"))

    def test_tree_exceeding_entry_limit_is_rejected(self):
        transport = FakeTransport(
            {
                "/commits/main": lambda: ok({"sha": SHA}),
                "/git/trees/": lambda: ok(
                    {
                        "tree": [tree_blob(f"f{i}.txt", f"{i:040d}", 1) for i in range(20)],
                        "truncated": False,
                    }
                ),
            }
        )
        code, _, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
                "--max-entries",
                "5",
            ],
            transport,
        )
        self.assertEqual(code, 2)
        self.assertIn("entry limit", err)

    def test_unknown_repository_is_a_usage_error_without_network_calls(self):
        transport = FakeTransport({})
        code, _, err = self._run(
            [
                "inspect-github",
                "other/nope",
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        self.assertEqual(code, 2)
        self.assertIn("not present in the local inventory", err)
        self.assertEqual(transport.calls, [])

    def test_refuses_pagination_or_content_outside_github_api(self):
        with self.assertRaises(DiscoveryError):
            GitHubReadOnlyClient("ghp_x", {FULL_NAME}, transport=FakeTransport({}))._get_json(
                "https://evil.example.com/repos/acme/api/contents/x"
            )

    def test_token_is_never_persisted_by_inspection(self):
        transport = self.route_success()
        self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        self.assertNotIn(b"inspect_secret", self.workflow.read_bytes())

    def test_missing_token_creates_no_snapshot(self):
        self.env.stop()
        try:
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("odp_core.cli.shutil.which", return_value=None),
            ):
                code, _, err = self._run(
                    [
                        "inspect-github",
                        FULL_NAME,
                        "--db",
                        str(self.registry),
                        "--workflow-db",
                        str(self.workflow),
                    ],
                    FakeTransport({}),
                )
        finally:
            self.env.start()
        self.assertEqual(code, 2)
        self.assertIn("ODP_GITHUB_TOKEN", err)
        self.assertIsNone(PortfolioWorkflowStore(self.workflow).latest_snapshot("github", "501"))

    def test_malformed_commit_sha_is_rejected(self):
        transport = FakeTransport({"/commits/main": lambda: ok({"sha": "not-a-sha"})})
        code, _, err = self._run(
            [
                "inspect-github",
                FULL_NAME,
                "--db",
                str(self.registry),
                "--workflow-db",
                str(self.workflow),
            ],
            transport,
        )
        self.assertEqual(code, 2)
        self.assertIn("SHA", err)


class TestCommandExtractionTests(unittest.TestCase):
    def test_extracts_from_package_json_scripts(self):
        snapshot = inspect_repository_tree(
            [tree_blob("package.json", "b1")],
            lambda _: json.dumps({"scripts": {"test": "jest --ci"}}),
            revision="rev",
        )
        self.assertTrue(any("jest --ci" in c for c in snapshot["test_commands"]))

    def test_ignores_malformed_package_json(self):
        snapshot = inspect_repository_tree(
            [tree_blob("package.json", "b1")], lambda _: "{not json", revision="rev"
        )
        self.assertEqual(snapshot["test_commands"], [])

    def test_dependency_manifest_classification(self):
        snapshot = inspect_repository_tree(
            [tree_blob("requirements.txt", "b1"), tree_blob("README.md", "b2")],
            lambda p: "-r base.txt\n" if p.endswith(".txt") else "# hi\n",
            revision="rev",
        )
        self.assertEqual(snapshot["dependency_manifests"], ["requirements.txt"])
        self.assertTrue(snapshot["has_readme"])


def io_pair():
    import io

    return io.StringIO(), io.StringIO()


if __name__ == "__main__":
    unittest.main()

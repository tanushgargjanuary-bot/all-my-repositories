"""End-to-end tests for scan history, completeness reporting and inventory export.

These tests exercise the real client, adapter, registry and workflow store. Only the
HTTP transport is replaced, so no network access is required or performed.
"""

import csv
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import main
from odp_core.github_discovery import DiscoveryError, GitHubReadOnlyClient
from odp_core.portfolio_workflows import PortfolioWorkflowStore


def repo(ident, full_name, **overrides):
    payload = {
        "id": ident,
        "full_name": full_name,
        "private": True,
        "default_branch": "main",
        "archived": False,
        "html_url": "https://github.com/" + full_name,
        "description": "sample repository",
        "owner": {"login": full_name.split("/")[0]},
    }
    payload.update(overrides)
    return payload


class FakeTransport:
    """Returns queued responses and records the URLs requested."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        if not self.responses:
            raise AssertionError("unexpected extra HTTP request: " + url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def ok(payload, headers=None):
    return (200, headers or {}, json.dumps(payload).encode("utf-8"))


def client_factory(transport, allowlist=None):
    def build(token, allow, *, max_pages=10, timeout=10, credential_source=None):
        return GitHubReadOnlyClient(
            token,
            allowlist if allowlist is not None else allow,
            transport=transport,
            max_pages=max_pages,
            timeout=timeout,
            credential_source=credential_source,
        )

    return build


class PortfolioScanHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.registry = self.base / "registry.sqlite3"
        self.workflow = self.base / "workflows.sqlite3"
        self.env = patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "ghp_test_token_value"}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_cli(self, argv, transport):
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("odp_core.cli.GitHubReadOnlyClient", client_factory(transport)),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def discover(self, transport, *extra):
        argv = [
            "discover-github",
            "--db",
            str(self.registry),
            "--workflow-db",
            str(self.workflow),
            *extra,
        ]
        return self.run_cli(argv, transport)

    # ---------- scan history and completeness ----------

    def test_first_run_uses_gh_login_and_default_databases(self):
        data_dir = self.base / "default-data"
        token = "local-gh-token-test-only"
        with (
            patch.dict(os.environ, {"ODP_DATA_DIR": str(data_dir)}, clear=True),
            patch("odp_core.cli.shutil.which", return_value="/usr/bin/gh"),
            patch(
                "odp_core.cli.subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=["gh"], returncode=0, stdout=token + "\n", stderr=""
                ),
            ) as gh_run,
        ):
            code, output, error = self.run_cli(
                ["discover-github"], FakeTransport([ok([repo(1, "owner/one")])])
            )
            self.assertEqual(code, 0, error)
            result = json.loads(output)
            self.assertEqual(result["resources_recorded"], 1)
            self.assertEqual(result["scan"]["status"], "complete")
            self.assertEqual(result["scope"], "all-accessible")
            self.assertTrue((data_dir / "portfolio.sqlite3").is_file())
            self.assertTrue((data_dir / "workflows.sqlite3").is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(data_dir.stat().st_mode), 0o700)
                self.assertEqual(
                    stat.S_IMODE((data_dir / "portfolio.sqlite3").stat().st_mode), 0o600
                )
            self.assertNotIn(token, output)
            self.assertNotIn(token.encode(), (data_dir / "portfolio.sqlite3").read_bytes())
            self.assertNotIn(token.encode(), (data_dir / "workflows.sqlite3").read_bytes())
            self.assertEqual(
                PortfolioWorkflowStore(data_dir / "workflows.sqlite3").scan_history("github")[0][
                    "identity"
                ],
                "github-cli|all-accessible",
            )
            gh_run.assert_called_once()

            code, output, error = self.run_cli(["repos-list"], FakeTransport([]))
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)["count"], 1)

    def test_complete_scan_is_recorded_and_reconciles_renames(self):
        first = FakeTransport([ok([repo(1, "owner/alpha"), repo(2, "owner/beta")])])
        code, out, _ = self.discover(first)
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["scan"]["status"], "complete")
        self.assertEqual(payload["scan"]["discovered"], 2)
        self.assertFalse(payload["scan"]["deletions_inferred"])
        self.assertEqual(payload["scan"]["renames"], [])

        # Same repository IDs, one renamed upstream. A complete scan may reconcile this.
        second = FakeTransport([ok([repo(1, "owner/alpha-renamed"), repo(2, "owner/beta")])])
        code, out, _ = self.discover(second)
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(
            payload["scan"]["renames"],
            [{"provider_id": "1", "from": "owner/alpha", "to": "owner/alpha-renamed"}],
        )
        self.assertFalse(payload["scan"]["deletions_inferred"])

        # Inventory is idempotent: two scans, still two resources, no duplicates.
        listing = json.loads(self._run(["repos-list", "--db", str(self.registry)])[1])
        self.assertEqual(listing["count"], 2)

    def test_partial_scan_cannot_reconcile_renames_or_deletions(self):
        complete = FakeTransport([ok([repo(1, "owner/alpha"), repo(2, "owner/beta")])])
        self.assertEqual(self.discover(complete)[0], 0)

        # A page-limited scan sees only one repository. It must not imply the other
        # was deleted, and must not report the rename as fact.
        partial_transport = FakeTransport(
            [
                ok(
                    [repo(1, "owner/alpha-renamed")],
                    {"Link": '<https://api.github.com/user/repos?page=2>; rel="next"'},
                ),
            ]
        )
        code, out, _ = self.discover(partial_transport, "--max-pages", "1")
        self.assertEqual(code, 3)
        payload = json.loads(out)
        self.assertTrue(payload["partial"])
        self.assertEqual(payload["scan"]["status"], "partial")
        self.assertEqual(payload["scan"]["renames"], [])
        self.assertFalse(payload["scan"]["deletions_inferred"])

        # The previously-known inventory is preserved, not truncated to the partial view.
        listing = json.loads(self._run(["repos-list", "--db", str(self.registry)])[1])
        self.assertEqual(listing["count"], 2)

        status = self._run(
            ["scan-status", "--workflow-db", str(self.workflow), "--identity", "pat|all-accessible"]
        )
        self.assertEqual(status[0], 3)
        self.assertEqual(json.loads(status[1])["status"], "partial")

    def test_scan_aborted_by_network_error_is_recorded_as_partial(self):
        transport = FakeTransport([DiscoveryError("network down")])
        code, _, err = self.discover(transport)
        self.assertEqual(code, 2)
        self.assertIn("network down", err)

        store = PortfolioWorkflowStore(self.workflow)
        runs = store.scan_history("github")
        self.assertEqual(len(runs), 1)
        # Critical: a crashed scan must never be left "running", because a running scan
        # would look like an in-flight baseline and hide the failure.
        self.assertEqual(runs[0]["status"], "partial")
        self.assertIsNotNone(runs[0]["finished_at"])
        self.assertTrue(any("aborted" in w for w in runs[0]["warnings"]))

        # A partial scan is not a baseline, so freshness reports no usable baseline.
        latest = store.latest_scan("github", "pat|all-accessible")
        self.assertEqual(latest["freshness"], "stale")

    def test_rate_limit_mid_pagination_is_partial(self):
        transport = FakeTransport(
            [
                ok(
                    [repo(1, "owner/alpha")],
                    {"Link": '<https://api.github.com/user/repos?page=2>; rel="next"'},
                ),
                (403, {"X-RateLimit-Remaining": "0", "Retry-After": "0"}, b"{}"),
                (403, {"X-RateLimit-Remaining": "0", "Retry-After": "0"}, b"{}"),
                (403, {"X-RateLimit-Remaining": "0", "Retry-After": "0"}, b"{}"),
            ]
        )
        code, out, _ = self.discover(transport, "--max-pages", "5")
        self.assertEqual(code, 3)
        payload = json.loads(out)
        self.assertEqual(payload["scan"]["status"], "partial")
        self.assertTrue(any("rate limit" in w for w in payload["warnings"]))

    def test_scan_history_and_status_commands(self):
        transport = FakeTransport([ok([repo(1, "owner/alpha")])])
        self.assertEqual(self.discover(transport)[0], 0)

        code, out, _ = self._run(["scans-list", "--workflow-db", str(self.workflow)])
        self.assertEqual(code, 0)
        listed = json.loads(out)
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["scans"][0]["status"], "complete")

        code, out, _ = self._run(
            ["scan-status", "--workflow-db", str(self.workflow), "--db", str(self.registry)]
        )
        self.assertEqual(code, 0)
        status = json.loads(out)
        self.assertEqual(status["status"], "complete")
        self.assertEqual(status["inventory_totals"], {"repository": 1})
        self.assertEqual(status["freshness"], "no-baseline")

    def test_unknown_identity_scan_status_exits_four(self):
        PortfolioWorkflowStore(self.workflow)
        code, _, err = self._run(
            ["scan-status", "--workflow-db", str(self.workflow), "--identity", "pat|nobody"]
        )
        self.assertEqual(code, 4)
        self.assertIn("no scan recorded", err)

    def test_scan_status_without_any_history_exits_four(self):
        PortfolioWorkflowStore(self.workflow)
        code, _, err = self._run(["scan-status", "--workflow-db", str(self.workflow)])
        self.assertEqual(code, 4)
        self.assertIn("no scan recorded for github", err)

    def test_second_complete_scan_marks_freshness_current(self):
        self.assertEqual(self.discover(FakeTransport([ok([repo(1, "owner/alpha")])]))[0], 0)
        self.assertEqual(self.discover(FakeTransport([ok([repo(1, "owner/alpha")])]))[0], 0)
        store = PortfolioWorkflowStore(self.workflow)
        latest = store.latest_scan("github", "pat|all-accessible")
        self.assertEqual(latest["freshness"], "current")
        self.assertIsNotNone(latest["last_complete_finished_at"])

    # ---------- token hygiene ----------

    def test_token_value_is_never_persisted_in_scan_history(self):
        transport = FakeTransport([ok([repo(1, "owner/alpha")])])
        self.assertEqual(self.discover(transport)[0], 0)
        raw = self.workflow.read_bytes()
        self.assertNotIn(b"ghp_test_token_value", raw)
        self.assertIn(b"pat|all-accessible", raw)

    # ---------- export ----------

    def test_export_json_to_file(self):
        self.assertEqual(self.discover(FakeTransport([ok([repo(1, "owner/alpha")])]))[0], 0)
        target = self.base / "out" / "inventory.json"
        code, out, _ = self._run(
            [
                "repos-export",
                "--db",
                str(self.registry),
                "--format",
                "json",
                "--output",
                str(target),
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["count"], 1)
        exported = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(exported["repositories"][0]["full_name"], "owner/alpha")
        self.assertEqual(exported["repositories"][0]["visibility"], "private")

    def test_export_csv_quotes_embedded_commas_and_newlines(self):
        transport = FakeTransport(
            [
                ok(
                    [
                        repo(1, "owner/alpha", description='has, a comma and a "quote"'),
                        repo(2, "owner/beta"),
                    ]
                )
            ]
        )
        self.assertEqual(self.discover(transport)[0], 0)
        target = self.base / "inventory.csv"
        code, _, _ = self._run(
            ["repos-export", "--db", str(self.registry), "--format", "csv", "--output", str(target)]
        )
        self.assertEqual(code, 0)
        text = target.read_text(encoding="utf-8")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["full_name"], "owner/alpha")
        self.assertEqual(rows[1]["full_name"], "owner/beta")
        # Round-trips through a real CSV reader, so embedded punctuation cannot
        # corrupt neighbouring rows.
        self.assertEqual(rows[0]["provider_resource_id"], "1")

    def test_export_on_missing_database_is_an_error_not_an_empty_success(self):
        """A missing database must not look like an empty inventory.

        Silently creating an empty registry turns a typo in --db into a "successful"
        export of zero repositories, indistinguishable from a real empty account.
        Read commands therefore open read-only and refuse to create.
        """
        missing = self.base / "never-created.sqlite3"
        code, _, err = self._run(["repos-export", "--db", str(missing)])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)
        self.assertFalse(missing.exists())

    def test_export_on_populated_empty_registry_returns_empty_set(self):
        """A registry that genuinely exists and holds nothing exports zero rows."""
        self.assertEqual(self.discover(FakeTransport([ok([])]))[0], 0)
        code, out, _ = self._run(["repos-export", "--db", str(self.registry)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["count"], 0)

    # ---------- freshness filtering ----------

    def test_stale_observations_are_hidden_unless_requested(self):
        self.assertEqual(self.discover(FakeTransport([ok([repo(1, "owner/alpha")])]))[0], 0)
        listing = json.loads(self._run(["repos-list", "--db", str(self.registry)])[1])
        self.assertEqual(listing["count"], 1)

        later = datetime.now(UTC) + timedelta(days=3)
        from odp_core.provider_registry import ProviderRegistry

        stale = list(ProviderRegistry(self.registry).list_resources(now=later))
        self.assertEqual(stale[0]["freshness"], "outdated")

        # Reproduce the same evaluation through the CLI by evaluating the registry as of
        # a later instant rather than patching the wall clock.
        from odp_core import cli as cli_module

        original = cli_module._repository_rows
        try:
            cli_module._repository_rows = lambda db: ProviderRegistry(db).list_resources(now=later)
            fresh = json.loads(self._run(["repos-list", "--db", str(self.registry)])[1])
            self.assertEqual(fresh["count"], 0)
            both = json.loads(
                self._run(["repos-list", "--db", str(self.registry), "--include-stale"])[1]
            )
            self.assertEqual(both["count"], 1)
        finally:
            cli_module._repository_rows = original

    # ---------- CLI safety ----------

    def test_missing_token_does_not_create_any_database(self):
        self.env.stop()
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("odp_core.cli.shutil.which", return_value=None),
        ):
            code, _, err = self._run(
                ["discover-github", "--db", str(self.registry), "--workflow-db", str(self.workflow)]
            )
        self.env.start()
        self.assertEqual(code, 2)
        self.assertIn("ODP_GITHUB_TOKEN", err)
        self.assertFalse(self.registry.exists())
        self.assertFalse(self.workflow.exists())

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()


class LatestScanTests(unittest.TestCase):
    def test_latest_scan_without_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PortfolioWorkflowStore(Path(tmp) / "workflows.sqlite3")
            with self.assertRaises(ValueError):
                store.latest_scan("github", "")
            self.assertIsNone(store.latest_scan("github", "pat|none"))

    def test_running_scan_reports_running_freshness(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PortfolioWorkflowStore(Path(tmp) / "workflows.sqlite3")
            store.start_scan("github", "pat|all-accessible")
            latest = store.latest_scan("github", "pat|all-accessible")
            self.assertEqual(latest["freshness"], "running")
            self.assertIsNone(latest["finished_at"])

    def test_scan_history_limit_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PortfolioWorkflowStore(Path(tmp) / "workflows.sqlite3")
            with self.assertRaises(ValueError):
                store.scan_history("github", 0)
            with self.assertRaises(ValueError):
                store.scan_history("github", 201)


if __name__ == "__main__":
    unittest.main()

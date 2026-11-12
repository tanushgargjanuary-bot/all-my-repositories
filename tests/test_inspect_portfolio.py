"""CLI integration tests for bounded portfolio-wide source inspection.

The tests use the real GitHub client and registry with a fake HTTP transport. No network
requests or repository-code execution are performed.
"""

from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

from odp_core.cli import main
from odp_core.github_discovery import GitHubReadOnlyClient
from odp_core.portfolio_workflows import PortfolioWorkflowStore
from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry

SHA = "0123456789abcdef0123456789abcdef01234567"


def ok(payload):
    return 200, {}, json.dumps(payload).encode("utf-8")


class RateLimitedTransport:
    def __init__(self):
        self.calls = 0

    def __call__(self, url, headers, timeout):
        self.calls += 1
        return 429, {"Retry-After": "0", "X-RateLimit-Remaining": "0"}, b"{}"


class FakeInspectionTransport:
    def __init__(self, failed_repository: str | None = None):
        self.failed_repository = failed_repository
        self.calls: list[str] = []

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        self_header = headers["Authorization"]
        if self_header != "Bearer ghp_inspect_test_token":
            raise AssertionError("unexpected GitHub authorization header")
        parsed = urlparse(url)
        parts = parsed.path.split("/")
        repository = "/".join(parts[2:4])
        if repository == self.failed_repository:
            return 404, {}, b"{}"
        if "/commits/" in parsed.path:
            return ok({"sha": SHA})
        if "/git/trees/" in parsed.path:
            return ok(
                {
                    "truncated": False,
                    "tree": [
                        {
                            "path": "README.md",
                            "type": "blob",
                            "mode": "100644",
                            "size": 20,
                            "sha": "readme-blob",
                        }
                    ],
                }
            )
        if "/contents/README.md" in parsed.path:
            content = base64.b64encode(b"# Project\nUseful context\n").decode("ascii")
            return ok({"type": "file", "encoding": "base64", "content": content})
        raise AssertionError("unexpected GitHub API request: " + url)


def seed_registry(path: Path, names: tuple[str, ...]) -> None:
    registry = ProviderRegistry(path)
    for index, name in enumerate(names, start=1):
        registry.record(
            ResourceObservation(
                provider="github",
                provider_resource_id=str(index),
                resource_type="repository",
                display_name=name,
                classification="confidential",
                source_uri=f"https://github.com/{name}",
                canonical_uri=f"https://github.com/{name}",
                observed_at=datetime.now(UTC),
                metadata={
                    "full_name": name,
                    "visibility": "private",
                    "default_branch": "main",
                    "archived": False,
                    "description": "test repository",
                },
            )
        )


class InspectPortfolioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.registry = self.root / "portfolio.sqlite3"
        self.workflow = self.root / "workflows.sqlite3"
        self.output = self.root / "packets"
        self.env = patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "ghp_inspect_test_token"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def run_cli(self, transport: FakeInspectionTransport, extra: list[str] | None = None):
        out, err = io.StringIO(), io.StringIO()
        real_client = GitHubReadOnlyClient

        def fake_client(token, allowlist, *, timeout=10, credential_source=None, **kwargs):
            return real_client(
                token,
                allowlist,
                timeout=timeout,
                credential_source=credential_source,
                transport=transport,
                **kwargs,
            )

        with (
            patch("odp_core.cli.GitHubReadOnlyClient", side_effect=fake_client),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = main(
                [
                    "inspect-portfolio",
                    "--db",
                    str(self.registry),
                    "--workflow-db",
                    str(self.workflow),
                    "--output-dir",
                    str(self.output),
                    *(extra or []),
                ]
            )
        return code, out.getvalue(), err.getvalue(), transport

    def test_inspects_selected_repositories_and_writes_evidence_packets(self):
        seed_registry(self.registry, ("owner/alpha", "owner/beta", "owner/gamma"))
        code, output, error, transport = self.run_cli(FakeInspectionTransport(), ["--limit", "2"])

        self.assertEqual(code, 0, error)
        report = json.loads(output)
        self.assertEqual(report["status"], "limited")
        self.assertEqual(report["inventory_available"], 3)
        self.assertEqual(report["inspected"], 2)
        self.assertEqual(report["remaining"], 1)
        self.assertEqual(len(transport.calls), 6)
        self.assertTrue((self.output / "portfolio-index.json").is_file())
        packet_paths = [Path(item["packet"]) for item in report["results"]]
        self.assertEqual(len(packet_paths), 2)
        for packet_path in packet_paths:
            packet = json.loads(packet_path.read_text(encoding="utf-8"))
            self.assertIn("untrusted data", packet["untrusted_content_notice"])
            self.assertEqual(packet["intelligence"]["execution_performed"], False)
            self.assertEqual(
                packet["intelligence"]["files"]["README.md"]["content"],
                "# Project\nUseful context\n",
            )
            self.assertNotIn("ghp_inspect_test_token", packet_path.read_text(encoding="utf-8"))
        snapshots = PortfolioWorkflowStore(self.workflow)
        self.assertEqual(snapshots.latest_snapshot("github", "1")["revision"], SHA)
        self.assertEqual(snapshots.latest_snapshot("github", "2")["revision"], SHA)
        self.assertIsNone(snapshots.latest_snapshot("github", "3"))

    def test_repository_query_and_partial_failure_are_reported_without_stopping_other_repos(self):
        seed_registry(self.registry, ("owner/alpha", "owner/beta"))
        code, output, error, _ = self.run_cli(
            FakeInspectionTransport(failed_repository="owner/alpha"),
            ["--query", "beta"],
        )
        self.assertEqual(code, 0, error)
        report = json.loads(output)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["inspected"], 1)
        self.assertEqual(report["results"][0]["repository"], "owner/beta")

    def test_partial_repository_failure_is_recorded_and_next_repository_is_inspected(self):
        seed_registry(self.registry, ("owner/alpha", "owner/beta"))
        code, output, error, transport = self.run_cli(
            FakeInspectionTransport(failed_repository="owner/alpha"), ["--limit", "2"]
        )
        self.assertEqual(code, 3, error)
        report = json.loads(output)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["failures"][0]["repository"], "owner/alpha")
        self.assertEqual(report["inspected"], 1)
        self.assertEqual(report["results"][0]["repository"], "owner/beta")
        self.assertEqual(len(transport.calls), 4)

    def test_content_budget_marks_packet_incomplete_instead_of_claiming_success(self):
        seed_registry(self.registry, ("owner/alpha",))
        code, output, error, _ = self.run_cli(FakeInspectionTransport(), ["--max-file-bytes", "1"])
        self.assertEqual(code, 3, error)
        report = json.loads(output)
        self.assertEqual(report["status"], "partial")
        self.assertTrue(report["content_incomplete"])
        self.assertTrue(report["results"][0]["content_incomplete"])
        packet = json.loads(Path(report["results"][0]["packet"]).read_text(encoding="utf-8"))
        self.assertEqual(packet["intelligence"]["files"], {})

    def test_rate_limit_stops_the_batch_and_reports_remaining_repositories(self):
        seed_registry(self.registry, ("owner/alpha", "owner/beta", "owner/gamma"))
        transport = RateLimitedTransport()
        with patch("odp_core.github_discovery.time.sleep"):
            code, output, error, _ = self.run_cli(transport, ["--limit", "3"])
        self.assertEqual(code, 3, error)
        report = json.loads(output)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["attempted"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["remaining"], 2)
        self.assertEqual(transport.calls, 3)

    def test_invalid_limit_fails_before_creating_output_or_calling_github(self):
        seed_registry(self.registry, ("owner/alpha",))
        transport = FakeInspectionTransport()
        code, _, error, _ = self.run_cli(transport, ["--limit", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--limit must be between 1 and 100", error)
        self.assertEqual(transport.calls, [])
        self.assertFalse(self.output.exists())

    def test_inspection_requires_an_inventory_and_gives_the_next_command(self):
        transport = FakeInspectionTransport()
        code, _, error, _ = self.run_cli(transport)
        self.assertEqual(code, 2)
        self.assertIn("run `odp discover-github` first", error)
        self.assertEqual(transport.calls, [])
        self.assertFalse(self.output.exists())

    def test_portfolio_summary_combines_scan_and_inspection_coverage(self):
        seed_registry(self.registry, ("owner/alpha", "owner/beta"))
        workflow = PortfolioWorkflowStore(self.workflow)
        scan_id = workflow.start_scan("github", "github-cli|all-accessible")
        workflow.finish_scan(
            scan_id,
            items=(("1", "owner/alpha"), ("2", "owner/beta")),
            pages=1,
            complete=True,
        )
        workflow.store_snapshot(
            provider="github",
            native_id="1",
            full_name="owner/alpha",
            revision=SHA,
            tree=[],
            facts={"files": {"README.md": {"content": "safe"}}},
        )
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(
                [
                    "portfolio-summary",
                    "--db",
                    str(self.registry),
                    "--workflow-db",
                    str(self.workflow),
                ]
            )
        self.assertEqual(code, 0, err.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["repository_count"], 2)
        self.assertEqual(report["visibility"], {"private": 2})
        self.assertEqual(report["archive_state"], {"archived": 0, "not_archived": 2, "unknown": 0})
        self.assertEqual(report["source_inspected_count"], 1)
        self.assertEqual(report["source_not_yet_inspected_count"], 1)
        self.assertEqual(report["source_content_incomplete_count"], 0)
        self.assertEqual(report["source_inspection_freshness_24h"]["current"], 1)
        self.assertEqual(report["latest_scan"]["status"], "complete")


if __name__ == "__main__":
    unittest.main()

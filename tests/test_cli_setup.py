"""Tests for first-run GitHub login and zero-configuration portfolio paths."""

import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import CliUsageError, _github_token, build_parser, main
from odp_core.github_discovery import GitHubReadOnlyClient


class GitHubLoginTests(unittest.TestCase):
    def test_environment_token_takes_precedence_without_calling_gh(self):
        with (
            patch.dict(os.environ, {"TEST_GITHUB_TOKEN": "env-token"}, clear=True),
            patch("odp_core.cli.shutil.which") as which,
        ):
            self.assertEqual(_github_token("TEST_GITHUB_TOKEN"), "env-token")
        which.assert_not_called()

    def test_existing_gh_login_is_used_without_printing_or_persisting_token(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("odp_core.cli.shutil.which", return_value="/usr/bin/gh"),
            patch(
                "odp_core.cli.subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=["gh"], returncode=0, stdout="local-test-token\n", stderr=""
                ),
            ) as run,
        ):
            self.assertEqual(_github_token("ODP_GITHUB_TOKEN"), "local-test-token")
        run.assert_called_once_with(
            ["/usr/bin/gh", "auth", "token", "--hostname", "github.com"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_missing_login_gives_setup_help_without_leaking_process_output(self):
        failure = subprocess.CalledProcessError(
            1, ["gh"], output="ghp-sensitive-test-value", stderr="auth failed"
        )
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("odp_core.cli.shutil.which", return_value="/usr/bin/gh"),
            patch("odp_core.cli.subprocess.run", side_effect=failure),
            self.assertRaises(CliUsageError) as caught,
        ):
            _github_token("ODP_GITHUB_TOKEN")
        self.assertIn("gh auth login", str(caught.exception))
        self.assertIn("ODP_GITHUB_TOKEN", str(caught.exception))
        self.assertNotIn("ghp-sensitive-test-value", str(caught.exception))
        self.assertNotIn("auth failed", str(caught.exception))

    def test_missing_gh_cli_gives_setup_help(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("odp_core.cli.shutil.which", return_value=None),
            self.assertRaisesRegex(CliUsageError, "gh auth login"),
        ):
            _github_token("ODP_GITHUB_TOKEN")

    def test_github_status_reports_login_and_never_the_token(self):
        secret = "ghp_private-test-token"

        def transport(url, headers, timeout):
            return (
                200,
                {"X-OAuth-Scopes": "read:org"},
                json.dumps({"login": "owner"}).encode(),
            )

        real_client = GitHubReadOnlyClient
        out = io.StringIO()
        with (
            patch.dict(os.environ, {"ODP_GITHUB_TOKEN": secret}, clear=True),
            patch(
                "odp_core.cli.GitHubReadOnlyClient",
                side_effect=lambda token, **kwargs: real_client(
                    token, transport=transport, **kwargs
                ),
            ),
            redirect_stdout(out),
        ):
            code = main(["github-status"])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report["login"], "owner")
        self.assertEqual(report["reported_scopes"], ["read:org"])
        self.assertNotIn(secret, out.getvalue())

    def test_branch_protection_command_reports_preflight_without_enabling_writes(self):
        secret = "ghp_branch-protection-token"
        report = {
            "repository": "owner/repo",
            "default_branch": "main",
            "branch_api_protected": True,
            "classic_protection_access": "available",
            "ruleset_visibility": "available",
            "ruleset_rule_types": [],
            "requirements": {"review_required": True, "status_checks_required": True},
            "preflight": "ready",
            "blocking_reasons": [],
            "write_operations_enabled": False,
            "scope_note": "read-only",
        }

        class FakeProtectionClient:
            def __init__(self, token, allowlist, *, credential_source):
                self.token = token
                self.allowlist = allowlist
                self.credential_source = credential_source

            def check_default_branch_protection(self, repository):
                self.repository = repository
                return report

            def credential_identity(self):
                return "pat|allowlist:owner/repo"

        out = io.StringIO()
        with (
            patch.dict(os.environ, {"ODP_GITHUB_TOKEN": secret}, clear=True),
            patch("odp_core.cli.GitHubReadOnlyClient", FakeProtectionClient),
            redirect_stdout(out),
        ):
            code = main(["check-branch-protection", "--repo", "owner/repo"])
        self.assertEqual(code, 0)
        rendered = json.loads(out.getvalue())
        self.assertEqual(rendered["preflight"], "ready")
        self.assertFalse(rendered["write_operations_enabled"])
        self.assertNotIn(secret, out.getvalue())

    def test_branch_protection_command_returns_denied_status_when_unverified(self):
        report = {
            "repository": "owner/repo",
            "default_branch": "main",
            "branch_api_protected": True,
            "classic_protection_access": "denied",
            "ruleset_visibility": "denied",
            "ruleset_rule_types": [],
            "requirements": {},
            "preflight": "unverified",
            "blocking_reasons": ["permission required"],
            "write_operations_enabled": False,
            "scope_note": "read-only",
        }

        class FakeProtectionClient:
            def __init__(self, token, allowlist, *, credential_source):
                pass

            def check_default_branch_protection(self, repository):
                return report

            def credential_identity(self):
                return "github-cli|allowlist:owner/repo"

        with (
            patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "token"}, clear=True),
            patch("odp_core.cli.GitHubReadOnlyClient", FakeProtectionClient),
            redirect_stdout(io.StringIO()),
        ):
            code = main(["check-branch-protection", "--repo", "owner/repo"])
        self.assertEqual(code, 5)


class DefaultDataPathTests(unittest.TestCase):
    def test_cli_restores_the_callers_umask_after_an_error(self):
        prior = os.umask(0o027)
        try:
            with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
                missing = Path(tmp) / "missing"
                code = main(
                    ["discover-local", "--root", str(missing), "--db", str(Path(tmp) / "r.sqlite3")]
                )
                observed = os.umask(0)
                os.umask(observed)
                self.assertEqual(code, 2)
                self.assertEqual(observed, 0o027)
        finally:
            os.umask(prior)

    @unittest.skipUnless(os.name == "posix", "POSIX symlink permissions are required")
    def test_default_data_symlink_is_rejected_without_chmodding_its_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir(mode=0o755)
            target.chmod(0o755)
            database = target / "portfolio.sqlite3"
            database.write_bytes(b"not a database")
            database.chmod(0o644)
            (root / "data").symlink_to(target, target_is_directory=True)
            old_cwd = Path.cwd()
            error = io.StringIO()
            try:
                os.chdir(root)
                with (
                    patch.dict(os.environ, {"ODP_DATA_DIR": ""}, clear=False),
                    redirect_stderr(error),
                ):
                    code = main(["repos-list"])
                self.assertEqual(code, 2)
                self.assertIn("data directory is a symlink", error.getvalue())
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)
                self.assertEqual(stat.S_IMODE(database.stat().st_mode), 0o644)
            finally:
                os.chdir(old_cwd)

    def test_portfolio_commands_share_configured_data_directory(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"ODP_DATA_DIR": tmp}, clear=False),
        ):
            parser = build_parser()
            discover = parser.parse_args(["discover-github"])
            listing = parser.parse_args(["repos-list"])
            inspect = parser.parse_args(["inspect-github", "owner/repo"])
            scans = parser.parse_args(["scans-list"])
        expected_portfolio = str(Path(tmp) / "portfolio.sqlite3")
        expected_workflow = str(Path(tmp) / "workflows.sqlite3")
        self.assertEqual(discover.db, expected_portfolio)
        self.assertEqual(discover.workflow_db, expected_workflow)
        self.assertEqual(listing.db, expected_portfolio)
        self.assertEqual(inspect.db, expected_portfolio)
        self.assertEqual(inspect.workflow_db, expected_workflow)
        self.assertEqual(scans.workflow_db, expected_workflow)

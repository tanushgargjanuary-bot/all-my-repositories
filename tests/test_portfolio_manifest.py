"""Tests for odp_core.portfolio_manifest reconciliation against org.yaml and repos.toml."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from odp_core.portfolio_manifest import reconcile_portfolio

ROOT = Path(__file__).resolve().parents[1]


class PortfolioManifestTests(unittest.TestCase):
    def test_reconciles_fixture_portfolio_and_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            repos_toml = d / "repos.toml"
            org_yaml = d / "org.yaml"
            manifests = d / "repos"
            manifests.mkdir()
            (manifests / "alpha.yaml").write_text("schema_version: 1\n", encoding="utf-8")
            repos_toml.write_text(
                '[[repos]]\nname = "alpha"\nvisibility = "PUBLIC"\narchived = false\ntier = "tier-1-hub"\n'
                '[[repos]]\nname = "beta"\nvisibility = "PRIVATE"\narchived = false\ntier = "unclassified"\n'
                '[[repos]]\nname = "old"\nvisibility = "PUBLIC"\narchived = true\ntier = "unclassified"\n',
                encoding="utf-8",
            )
            org_yaml.write_text(
                "schema_version: 1\norganization:\n  owner: demo\ntier_targets:\n  A: 1\n"
                "classification_policy:\n  missing_manifest_fails_closed: true\n",
                encoding="utf-8",
            )
            report = reconcile_portfolio(repos_toml, org_yaml, manifests)
            self.assertEqual(report["active_repos"], 2)
            self.assertEqual(report["archived_count"], 1)
            self.assertEqual(report["unclassified_repos"], ["beta"])
            self.assertEqual(report["missing_manifest_count"], 1)
            self.assertEqual(report["status"], "needs_classification")

    def test_runs_against_real_repository_files(self) -> None:
        report = reconcile_portfolio(ROOT / "repos.toml", ROOT / "org.yaml", ROOT / "repos")
        self.assertGreater(report["total_repos"], 0)
        self.assertEqual(report["owner"], "tanushgargjanuary-bot")

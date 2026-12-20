"""Validate all organization repository manifests under repos/*.yaml."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import unittest

import yaml
from jsonschema import ValidationError

from odp_core.repo_manifest_validation import repository_manifest_validator


ROOT = Path(__file__).resolve().parents[1]
REPOS_DIR = ROOT / "repos"

EXPECTED_CORE_REPOS = (
    "all-my-repositories",
    "Ultron-Jarvis",
    "ultron",
    "Agent-Universal-Devkit",
    "token-saver",
    "DistroBridge",
    "MinoCraft",
    "Create-Bureaucracy-Minecraft-Modpack-",
    "win2lin",
    "SLM-Training",
    "ci-templates",
    "antigravity-cua",
    "Cybersecurity-Lab",
    "ThumbForge",
    "Comparing-programming-language-speeds",
)


def _load_yaml(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise AssertionError(f"{path} must parse to a YAML mapping")
    return data


class OrgRepoManifestsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.org = _load_yaml(ROOT / "org.yaml")
        cls.owner = cls.org["organization"]["owner"]
        cls.validator = repository_manifest_validator(
            ROOT / cls.org["registry"]["repo_manifest_schema"]
        )
        cls.manifest_paths = sorted(REPOS_DIR.glob("*.yaml"))

    def test_expected_core_repo_manifests_exist(self) -> None:
        present = {path.stem for path in self.manifest_paths}
        missing = sorted(set(EXPECTED_CORE_REPOS) - present)
        self.assertEqual(missing, [], f"missing core repo manifests: {missing}")

    def test_every_manifest_validates_against_canonical_schema(self) -> None:
        self.assertTrue(self.manifest_paths, "repos/ must contain repository manifests")
        seen_names: set[str] = set()
        for path in self.manifest_paths:
            with self.subTest(manifest=path.name):
                manifest = _load_yaml(path)
                try:
                    self.validator.validate(manifest)
                except ValidationError as exc:
                    self.fail(f"{path.name} failed schema validation: {exc.message}")
                full_name = manifest["repository"]["full_name"]
                expected_name = f"{self.owner}/{path.stem}"
                self.assertEqual(
                    full_name,
                    expected_name,
                    f"{path.name} full_name must match filename and org owner",
                )
                self.assertNotIn(full_name, seen_names, f"duplicate manifest for {full_name}")
                seen_names.add(full_name)

    def test_tier_counts_do_not_exceed_org_targets(self) -> None:
        counts = Counter(_load_yaml(path)["tier"] for path in self.manifest_paths)
        targets = self.org["tier_targets"]
        for tier, ceiling in targets.items():
            with self.subTest(tier=tier):
                self.assertLessEqual(
                    counts[tier],
                    ceiling,
                    f"tier {tier} has {counts[tier]} manifests, exceeding target {ceiling}",
                )

    def test_manifests_keep_fail_closed_defaults_and_workflow_protection(self) -> None:
        for path in self.manifest_paths:
            with self.subTest(manifest=path.name):
                manifest = _load_yaml(path)
                self.assertIn(".github/workflows/**", manifest["protected_paths"])
                self.assertEqual(manifest["autonomy_level"], 0)
                self.assertEqual(manifest["monthly_budget_inr"], 0)
                self.assertEqual(manifest["tier0_allowlist"], [])

    def test_local_only_manifests_enforce_lab_containment(self) -> None:
        cyber = _load_yaml(REPOS_DIR / "Cybersecurity-Lab.yaml")
        self.assertEqual(cyber["data_classification"], "LOCAL_ONLY")
        for path in self.manifest_paths:
            manifest = _load_yaml(path)
            if manifest["data_classification"] != "LOCAL_ONLY":
                continue
            with self.subTest(manifest=path.name):
                self.assertEqual(manifest["runner_profile"], "lab-isolated")
                self.assertLessEqual(manifest["autonomy_level"], 1)
                self.assertIn(manifest["verification_regime"], {"strict", "safety_critical"})
                containment = manifest["containment"]
                self.assertEqual(containment["network_boundary"], "lab_network_only")
                self.assertIs(containment["internet_egress"], False)
                self.assertEqual(containment["host_access"], "restricted")
                self.assertEqual(containment["credentials"], "none")
        self.assertEqual(cyber["containment"]["allowed_destinations"], [])


if __name__ == "__main__":
    unittest.main()

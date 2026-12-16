import json
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class RepoManifestContractTests(unittest.TestCase):
    def test_repo_schema_defines_required_governance_fields(self):
        schema = json.loads((ROOT / "schemas/repo-manifest.schema.json").read_text())
        required = set(schema["required"])
        self.assertTrue({
            "tier", "topology", "lifecycle_state", "autonomy_level",
            "verification_regime", "data_classification", "runner_profile",
            "monthly_budget_inr", "protected_paths", "tier0_allowlist"
        }.issubset(required))
        self.assertEqual(schema["properties"]["tier"]["enum"], ["A", "B", "C", "D"])

    def test_local_only_is_conditionally_contained(self):
        schema = json.loads((ROOT / "schemas/repo-manifest.schema.json").read_text())
        conditional = schema["allOf"][0]["then"]
        self.assertIn("containment", conditional["required"])
        self.assertEqual(conditional["properties"]["runner_profile"]["const"], "lab-isolated")
        self.assertEqual(conditional["properties"]["autonomy_level"]["maximum"], 1)
        containment = schema["properties"]["containment"]["properties"]
        self.assertEqual(containment["internet_egress"]["const"], False)
        self.assertEqual(containment["network_boundary"]["const"], "lab_network_only")

    def test_org_defaults_fail_closed_and_counts_match_approved_targets(self):
        org = yaml.safe_load((ROOT / "org.yaml").read_text())
        self.assertEqual(org["defaults"]["autonomy_level"], 0)
        self.assertEqual(org["defaults"]["runner_profile"], "none")
        self.assertEqual(org["defaults"]["tier0_allowlist"], [])
        self.assertEqual(org["tier_targets"], {"A": 5, "B": 14, "C": 22, "D": 14})
        self.assertTrue(org["classification_policy"]["missing_manifest_fails_closed"])

    def test_example_manifest_is_valid_yaml_and_uses_only_declared_tiers(self):
        manifest = yaml.safe_load((ROOT / "templates/repo-manifest.example.yaml").read_text())
        self.assertIn(manifest["tier"], {"A", "B", "C", "D"})
        self.assertIn("data_classification", manifest)
        self.assertIsInstance(manifest["monthly_budget_inr"], (int, float))


if __name__ == "__main__":
    unittest.main()

import copy
import json
from pathlib import Path
import unittest

import yaml
from jsonschema import Draft202012Validator, ValidationError

from odp_core.repo_manifest_validation import repository_manifest_validator


ROOT = Path(__file__).resolve().parents[1]


def load_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def assert_valid(test, validator, instance):
    try:
        validator.validate(instance)
    except ValidationError as error:
        test.fail(f"manifest unexpectedly failed validation: {error.message}")


def assert_invalid(test, validator, instance):
    with test.assertRaises(ValidationError):
        validator.validate(instance)


def assert_fail_closed_org_defaults(test, org):
    defaults = org["defaults"]
    test.assertEqual(0, defaults["autonomy_level"])
    test.assertEqual("none", defaults["runner_profile"])
    test.assertEqual([], defaults["tier0_allowlist"])
    test.assertEqual(0, defaults["monthly_budget_inr"])


class RepoManifestContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_validator = repository_manifest_validator(ROOT / "schemas/repo-manifest.schema.json")
        org_schema = json.loads((ROOT / "schemas/org-manifest.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(org_schema)
        cls.org_validator = Draft202012Validator(org_schema)

    def valid_local_only_manifest(self):
        manifest = load_yaml(ROOT / "templates/repo-manifest.example.yaml")
        manifest.update({
            "data_classification": "LOCAL_ONLY",
            "runner_profile": "lab-isolated",
            "verification_regime": "strict",
            "autonomy_level": 1,
            "containment": {
                "network_boundary": "lab_network_only",
                "internet_egress": False,
                "allowed_destinations": ["10.20.0.1", "10.20.0.0/24", "2001:db8::/48"],
                "host_access": "restricted",
                "credentials": "none"
            }
        })
        return manifest

    def test_repository_example_validates_against_repository_schema(self):
        manifest = load_yaml(ROOT / "templates/repo-manifest.example.yaml")
        assert_valid(self, self.repo_validator, manifest)

    def test_non_local_manifest_does_not_require_lab_containment(self):
        manifest = load_yaml(ROOT / "templates/repo-manifest.example.yaml")
        self.assertNotIn("containment", manifest)
        assert_valid(self, self.repo_validator, manifest)

    def test_valid_local_only_manifest_is_accepted(self):
        assert_valid(self, self.repo_validator, self.valid_local_only_manifest())

    def test_local_only_requires_every_containment_field(self):
        baseline = self.valid_local_only_manifest()
        assert_invalid(self, self.repo_validator, {**baseline, "containment": None})
        for field in ("network_boundary", "internet_egress", "allowed_destinations", "host_access", "credentials"):
            with self.subTest(missing=field):
                invalid = copy.deepcopy(baseline)
                del invalid["containment"][field]
                assert_invalid(self, self.repo_validator, invalid)

    def test_local_only_rejects_each_unsafe_boundary(self):
        cases = [
            ("runner_profile", "github-hosted-linux"),
            ("verification_regime", "basic"),
            ("autonomy_level", 2),
        ]
        for field, value in cases:
            with self.subTest(field=field):
                invalid = copy.deepcopy(self.valid_local_only_manifest())
                invalid[field] = value
                assert_invalid(self, self.repo_validator, invalid)

        containment_cases = [
            ("network_boundary", "internet"),
            ("internet_egress", True),
            ("host_access", "unrestricted"),
            ("credentials", "available"),
        ]
        for field, value in containment_cases:
            with self.subTest(containment=field):
                invalid = copy.deepcopy(self.valid_local_only_manifest())
                invalid["containment"][field] = value
                assert_invalid(self, self.repo_validator, invalid)

    def test_ip_and_cidr_values_are_semantically_validated_by_canonical_api(self):
        valid = self.valid_local_only_manifest()
        assert_valid(self, self.repo_validator, valid)
        for destination in ("....", "deadbeef", "1.2.3.4/999", "256.1.1.1", "2001:db8::/129"):
            with self.subTest(destination=destination):
                invalid = copy.deepcopy(valid)
                invalid["containment"]["allowed_destinations"] = [destination]
                assert_invalid(self, self.repo_validator, invalid)

    def test_org_defaults_yaml_validates_against_org_schema(self):
        org = load_yaml(ROOT / "org.yaml")
        assert_valid(self, self.org_validator, org)
        self.assertEqual(org["tier_targets"], {"A": 5, "B": 14, "C": 22, "D": 14})

    def test_org_defaults_remain_fail_closed(self):
        org = load_yaml(ROOT / "org.yaml")
        assert_fail_closed_org_defaults(self, org)

        unsafe_mutations = [
            (("autonomy_level",), 1),
            (("runner_profile",), "lab-isolated"),
            (("tier0_allowlist",), ["repository.write"]),
            (("monthly_budget_inr",), 1),
        ]
        for (field,), value in unsafe_mutations:
            with self.subTest(default=field):
                mutated = copy.deepcopy(org)
                mutated["defaults"][field] = value
                with self.assertRaises(AssertionError):
                    assert_fail_closed_org_defaults(self, mutated)

    def test_org_schema_rejects_out_of_range_defaults_and_wrong_targets(self):
        org = load_yaml(ROOT / "org.yaml")
        invalid_defaults = copy.deepcopy(org)
        invalid_defaults["defaults"]["autonomy_level"] = 5
        assert_invalid(self, self.org_validator, invalid_defaults)
        invalid_targets = copy.deepcopy(org)
        invalid_targets["tier_targets"]["D"] = 15
        assert_invalid(self, self.org_validator, invalid_targets)

    def test_both_schemas_are_valid_draft_2020_12_schemas(self):
        # check_schema raises SchemaError on an invalid schema; asserting its
        # None return makes the expectation explicit instead of implicit.
        self.assertIsNone(Draft202012Validator.check_schema(
            json.loads((ROOT / "schemas/repo-manifest.schema.json").read_text(encoding="utf-8"))
        ))
        self.assertIsNone(Draft202012Validator.check_schema(
            json.loads((ROOT / "schemas/org-manifest.schema.json").read_text(encoding="utf-8"))
        ))


if __name__ == "__main__":
    unittest.main()

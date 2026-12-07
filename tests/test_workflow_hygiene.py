"""Tests for the workflow hygiene gate.

The gate exists because a one-time fix decays. So these tests do the thing that
matters: plant each defect and assert the gate catches it. A checker that only ever
passes is not a check.
"""
import pathlib
import sys
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import check_workflow_hygiene as hygiene  # noqa: E402

SHA = "11bd71901bbe5b1630ceea73d27597364c9af683"

GOOD = textwrap.dedent(f"""\
    name: good
    on: workflow_dispatch
    permissions:
      contents: read
    jobs:
      t:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@{SHA}
            with:
              persist-credentials: false
          - name: safe
            env:
              REPOS: ${{{{ inputs.repos }}}}
            run: echo "$REPOS"
    """)


class TheRealWorkflowsPassTests(unittest.TestCase):
    def test_the_repository_is_clean(self):
        self.assertEqual(hygiene.main([]), 0)


class PinTests(unittest.TestCase):
    def test_a_tag_is_refused(self):
        text = GOOD.replace(f"actions/checkout@{SHA}", "actions/checkout@v4")
        findings = hygiene.scan_text(text)
        self.assertTrue(any("not pinned" in f for f in findings))

    def test_a_branch_name_is_refused(self):
        text = GOOD.replace(f"actions/checkout@{SHA}", "actions/checkout@main")
        self.assertTrue(any("not pinned" in f for f in hygiene.scan_text(text)))

    def test_a_full_sha_is_accepted(self):
        self.assertEqual([f for f in hygiene.scan_text(GOOD) if "pinned" in f], [])

    def test_a_local_action_is_not_pinning_checked(self):
        """A local action is this repository's own code; there is nothing to pin."""
        text = GOOD.replace(f"uses: actions/checkout@{SHA}",
                            "uses: ./.github/actions/local")
        text = text.replace("\n            with:\n"
                            "              persist-credentials: false", "")
        self.assertFalse(any("not pinned" in f for f in hygiene.scan_text(text)))


class InjectionTests(unittest.TestCase):
    def test_an_expression_in_a_run_block_is_refused(self):
        text = GOOD.replace('run: echo "$REPOS"', 'run: echo "${{ inputs.repos }}"')
        self.assertTrue(any("inside a run: block" in f
                            for f in hygiene.scan_text(text)))

    def test_an_expression_in_a_multiline_run_is_refused(self):
        text = GOOD.replace('run: echo "$REPOS"',
                            'run: |\n              echo "${{ inputs.repos }}"')
        self.assertTrue(any("inside a run: block" in f
                            for f in hygiene.scan_text(text)))

    def test_an_expression_outside_a_run_block_is_allowed(self):
        """matrix: and with: values legitimately contain expressions."""
        self.assertFalse(any("inside a run: block" in f
                             for f in hygiene.scan_text(GOOD)))


class PermissionTests(unittest.TestCase):
    def test_a_missing_permissions_block_is_refused(self):
        text = GOOD.replace("permissions:\n  contents: read\n", "")
        self.assertTrue(any("no permissions block" in f
                            for f in hygiene.scan_text(text)))

    def test_a_job_level_permissions_block_counts(self):
        text = GOOD.replace("permissions:\n  contents: read\n", "")
        text = text.replace("    runs-on: ubuntu-latest",
                            "    runs-on: ubuntu-latest\n    permissions:\n      contents: read")
        self.assertFalse(any("no permissions" in f for f in hygiene.scan_text(text)))


class CredentialTests(unittest.TestCase):
    def test_a_checkout_without_persist_false_is_refused(self):
        text = GOOD.replace("          persist-credentials: false\n", "")
        self.assertTrue(any("persist-credentials" in f
                            for f in hygiene.scan_text(text)))

    def test_a_declared_push_exception_is_allowed(self):
        text = GOOD.replace("          persist-credentials: false",
                            "          persist-credentials: true  # workflow-hygiene: allow-persist-credentials")
        self.assertFalse(any("persist-credentials: false" in f
                             for f in hygiene.scan_text(text)))


class WriteScopeTests(unittest.TestCase):
    def test_contents_write_is_refused(self):
        text = GOOD.replace("  contents: read", "  contents: write")
        self.assertTrue(any("contents: write" in f for f in hygiene.scan_text(text)))

    def test_a_documented_exception_is_allowed(self):
        text = GOOD.replace("  contents: read",
                            "  contents: write  # workflow-hygiene: allow-contents-write")
        self.assertFalse(any("contents: write" in f for f in hygiene.scan_text(text)))

    def test_a_job_level_exception_is_also_checked(self):
        text = GOOD.replace("    runs-on: ubuntu-latest",
                            "    runs-on: ubuntu-latest\n    permissions:\n      contents: write")
        self.assertTrue(any("contents: write" in f for f in hygiene.scan_text(text)))


class ConsistencyTests(unittest.TestCase):
    def test_two_pins_for_one_action_are_refused(self):
        other = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        files = {"a.yml": GOOD,
                 "b.yml": GOOD.replace(SHA, other if other != SHA else "0" * 40)}
        findings = hygiene.scan_consistency(files)
        self.assertTrue(any("different commits" in f for f in findings))

    def test_one_pin_used_twice_is_fine(self):
        self.assertEqual(
            hygiene.scan_consistency({"a.yml": GOOD, "b.yml": GOOD}), [])

    def test_a_secret_without_an_environment_is_refused(self):
        text = GOOD.replace("jobs:\n", "jobs:\n", 1).replace(
            'run: echo "$REPOS"',
            'run: echo "$REPOS"\n        env:\n          TOKEN: ${{ secrets.SOME_TOKEN }}')
        findings = hygiene.scan_consistency({"a.yml": text})
        self.assertTrue(any("no environment" in f for f in findings))

    def test_a_secret_with_an_environment_is_allowed(self):
        text = GOOD.replace("    runs-on: ubuntu-latest",
                            "    runs-on: ubuntu-latest\n    environment: fleet")
        text = text.replace('run: echo "$REPOS"',
                            'run: echo "$REPOS ${{ secrets.SOME_TOKEN }}"')
        self.assertEqual(hygiene.scan_consistency({"a.yml": text}), [])


class CommandTests(unittest.TestCase):
    def test_a_directory_with_no_workflows_exits_two(self):
        self.assertEqual(hygiene.main([str(ROOT / "tools")]), 2)
        self.assertEqual(hygiene.main(["/nonexistent-directory"]), 2)

    def test_a_violating_directory_exits_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "bad.yml"
            path.write_text(GOOD.replace(f"@{SHA}", "@v4"), encoding="utf-8")
            self.assertEqual(hygiene.main([tmp]), 1)


if __name__ == "__main__":
    unittest.main()

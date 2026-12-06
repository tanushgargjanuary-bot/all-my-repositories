"""Rules learned from real mistakes, enforced mechanically where possible.

Each test here corresponds to an entry in `docs/AGENT_MISTAKE_LOG.md`. The log
explains the reasoning; this file makes sure the reasoning cannot be quietly
undone by a later "cleanup".

The distinction that matters:

* Code can be restored from git, so a deletion is recoverable.
* A rule that only exists in prose gets ignored. Anything worth a rule is worth
  a check.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "AGENT_MISTAKE_LOG.md"


class ProtectedIntegrationTests(unittest.TestCase):
    """2026-12-05: a parked integration was deleted because a request was vague.

    "Forget DistroBridge" meant leave it out of the conversation. The wrapper
    mode, the container walkthrough and the owner guidance were removed anyway.
    These checks make that specific class of deletion impossible to do by
    accident: they fail loudly and the log explains why.
    """

    def test_wrapper_conversion_mode_still_exists(self):
        source = (ROOT / "src" / "odp_core" / "debconvert.py").read_text(encoding="utf-8")
        self.assertIn("_stage_wrapper", source,
                      "The DistroBridge wrapper mode was removed. It is parked, not "
                      "cancelled - see docs/AGENT_MISTAKE_LOG.md before deleting it.")
        self.assertIn("distrobridge install", source.lower())

    def test_wrapper_mode_is_still_offered_on_the_command_line(self):
        cli = (ROOT / "src" / "odp_core" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('"wrapper"', cli,
                      "convert-deb lost --mode wrapper; see docs/AGENT_MISTAKE_LOG.md")

    def test_container_walkthrough_is_still_documented(self):
        guide = (ROOT / "docs" / "TLAUNCHER_ON_ARCH.md").read_text(encoding="utf-8")
        self.assertIn("distrobridge environment create", guide.lower(),
                      "The DistroBridge container walkthrough was removed; it is parked, "
                      "not cancelled.")

    def test_owner_guide_still_describes_distrobridge(self):
        guide = (ROOT / "docs" / "OWNER_GUIDE_DEB_AND_CONTROL.md").read_text(encoding="utf-8")
        self.assertIn("distrobridge", guide.lower())

    def test_the_wrapper_mode_still_produces_a_runnable_package(self):
        """Presence is not enough: a restored integration has to actually work."""
        import shutil
        import subprocess
        import sys
        import tarfile
        import tempfile

        if shutil.which("dpkg-deb") is None:
            self.skipTest("dpkg-deb is needed to build a fixture package")
        sys.path.insert(0, str(ROOT / "src"))
        sys.path.insert(0, str(ROOT / "tools"))
        import analyze_deb  # noqa: PLC0415
        from odp_core import debconvert  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pkg = root / "pkg"
            (pkg / "DEBIAN").mkdir(parents=True)
            (pkg / "usr" / "bin").mkdir(parents=True)
            (pkg / "DEBIAN" / "control").write_text(
                "Package: fixture\nVersion: 1\nArchitecture: amd64\n"
                "Maintainer: x <x@example.com>\nDescription: f\n", encoding="utf-8")
            (pkg / "usr" / "bin" / "fixture").write_text("#!/bin/sh\n", encoding="utf-8")
            deb = root / "fixture.deb"
            subprocess.run(["dpkg-deb", "--build", str(pkg), str(deb)],
                           check=True, capture_output=True)
            result = debconvert.build_arch_package(
                deb, root / "out", mode="wrapper", deb_analyze=analyze_deb.analyze)
            with tarfile.open(result.output) as tar:
                script = tar.extractfile("usr/bin/fixture").read().decode()
                mode = tar.getmember("usr/bin/fixture").mode
        self.assertIn("distrobridge install", script)
        self.assertEqual(mode & 0o777, 0o755)


class MistakeLogStructureTests(unittest.TestCase):
    """A log that decays into a list of incidents stops working.

    Each entry must carry the generalisation, because the generalisation is the
    thing that prevents the next mistake.
    """

    REQUIRED = ("### Root cause", "### The general failure class", "### Rules adopted")

    def setUp(self):
        if not LOG.is_file():
            self.fail("docs/AGENT_MISTAKE_LOG.md is missing: it records why past "
                      "mistakes happened and how to avoid repeating them.")
        self.text = LOG.read_text(encoding="utf-8")

    def test_every_entry_has_a_root_cause_and_a_generalisation(self):
        entries = re.split(r"^## (?!Adding an entry)", self.text, flags=re.M)[1:]
        self.assertTrue(entries, "the log has no entries")
        for entry in entries:
            title = entry.splitlines()[0].strip()
            for section in self.REQUIRED:
                self.assertIn(section, entry, f"entry {title!r} lacks {section!r}")

    def test_every_entry_states_what_is_mechanically_checked(self):
        entries = re.split(r"^## (?!Adding an entry)", self.text, flags=re.M)[1:]
        for entry in entries:
            title = entry.splitlines()[0].strip()
            self.assertIn("### Mechanically checked", entry,
                          f"entry {title!r} does not say how it is enforced")


class AmbiguousInstructionTests(unittest.TestCase):
    """Guard the wording that caused the incident.

    Not a substitute for judgement, but it keeps the distinction visible in the
    repository rather than only in one person's memory.
    """

    def test_the_log_defines_scope_words_separately_from_artifact_words(self):
        text = LOG.read_text(encoding="utf-8")
        for word in ("forget", "remove"):
            self.assertIn(word, text.lower())
        self.assertIn("scope-of-conversation", text)


if __name__ == "__main__":
    unittest.main()


class CatalogueStructureTests(unittest.TestCase):
    """The catalogue is useless if it quietly loses its generalisations.

    Every row must carry the *why* (the trap) as well as the action, because the
    trap is what recurs. A file of bare don'ts gets skimmed and forgotten.
    """

    CATALOGUE = ROOT / "docs" / "MISTAKE_CATALOGUE.md"

    def setUp(self):
        if not self.CATALOGUE.is_file():
            self.fail("docs/MISTAKE_CATALOGUE.md is missing")
        self.text = self.CATALOGUE.read_text(encoding="utf-8")

    def test_covers_the_classes_that_have_bitten(self):
        lowered = self.text.lower()
        # One anchor per class: instruction handling, honesty, borrowing code,
        # vetting impressive repositories, technical work, communication.
        for anchor in ("scope word", "label every claim", "read `license`",
                       "placeholder", "cannot fail", "decision the owner"):
            self.assertIn(anchor, lowered, f"catalogue lost the {anchor!r} anchor")

    def test_every_row_states_the_trap_and_an_action(self):
        rows = [line for line in self.text.splitlines()
                if line.startswith("| ") and not line.startswith("| # ")
                and "---" not in line]
        self.assertGreater(len(rows), 20, "the catalogue has lost most of its rows")
        for row in rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            self.assertGreaterEqual(len(cells), 4, f"malformed row: {row[:60]!r}")
            self.assertTrue(cells[2], f"row without a cause: {row[:60]!r}")
            self.assertTrue(cells[3], f"row without an action: {row[:60]!r}")


class RepoVettingDocTests(unittest.TestCase):
    """Vetting advice is only useful if the checklist survives edits."""

    def test_checklist_sections_exist(self):
        text = (ROOT / "docs" / "REPO_VETTING.md").read_text(encoding="utf-8")
        for section in ("Can I run it", "Is it maintained", "May I use it",
                        "Does anyone check it"):
            self.assertIn(section, text)
        self.assertIn("AGPL", text)
        self.assertIn("not a paper", text.lower())


class Phase1ExecutionOverrideTests(unittest.TestCase):
    """2026-12-05: Phase 1 needs to compile, test, and use fixture policies.

    The audit-phase rules ("only main", "never execute code", "don't modify
    policies") halted the build. AGENTS.md now has a Phase 1 Execution Override.
    These checks pin the *boundary* of that override, because an override that
    is only prose will widen on its own.

    What is pinned:

    * the override section exists and names the feature branch;
    * the shipped policy bundle is NOT modified by tests — the vacuous-gate-4
      finding must be fixed with a fixture, never by editing ultron-base.cedar;
    * no production code path can reach a test fixture policy.
    """

    AGENTS = ROOT / "AGENTS.md"
    SHIPPED_POLICY = ROOT / "policy" / "ultron-base.cedar"

    def test_the_override_section_exists(self):
        text = self.AGENTS.read_text(encoding="utf-8")
        self.assertIn("## Phase 1 Execution Override", text,
                      "The Phase 1 Execution Override section was removed. Without it "
                      "agents halt on the audit-phase main-branch rule.")
        self.assertIn("arena/f980ec06-all-my-repositories", text,
                      "The override must name the authorised feature branch explicitly.")

    def test_the_override_authorises_building_and_testing(self):
        text = self.AGENTS.read_text(encoding="utf-8")
        for phrase in ("cargo build", "cargo test"):
            self.assertIn(phrase, text,
                          f"The override no longer authorises `{phrase}`.")

    def test_the_override_still_forbids_editing_the_shipped_policy(self):
        """The one place the override is restricted, and the reason it exists.

        Making a test pass by editing the artifact under test is the failure
        mode docs/AGENT_MISTAKE_LOG.md records. The override authorises a
        *fixture* bundle, never this file.
        """
        text = self.AGENTS.read_text(encoding="utf-8")
        self.assertIn("Not authorised", text,
                      "The override lost its boundary. It must authorise fixture "
                      "policies while refusing edits to the shipped bundle.")
        self.assertIn("policy/ultron-base.cedar", text,
                      "The override must name policy/ultron-base.cedar as off-limits.")

    def test_the_shipped_policy_is_byte_stable(self):
        """Pin the shipped bundle so a change cannot land quietly.

        The digest has changed once, deliberately: on 2026-12-05 the owner
        authorised adding a `file.write` permit under /home/ for user-typed
        provenance, because gate 4 was vacuous without it (the deny came from
        the absence of a permit, not from the remote-content forbid).

        This assertion is what forces any *future* change to be a deliberate,
        reviewed act with the digest updated in the same commit, rather than a
        drive-by "temporary permit" to make a test pass.
        """
        import hashlib
        digest = hashlib.sha256(self.SHIPPED_POLICY.read_bytes()).hexdigest()
        self.assertEqual(
            digest,
            "35f479d48a582307eccd92dbe3ef136a6e41f75cf5fa87a74d20b1cf68e0c0d3",
            "policy/ultron-base.cedar changed. If this is a deliberate policy "
            "amendment (blueprint §4.3/§7), update this digest in the same commit "
            "and say so. If it was to make a test pass, revert it and use a "
            "fixture bundle instead -- see the Phase 1 Execution Override in "
            "AGENTS.md.",
        )

    def test_no_production_code_reaches_a_test_fixture_policy(self):
        """A fixture that production can load is not a fixture."""
        offenders = []
        for path in (ROOT / "crates").rglob("*.rs"):
            # Tests may use fixtures; the library may not.
            if "/tests/" in path.as_posix() or path.name.endswith("_test.rs"):
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "fixture" in source.lower() and ".cedar" in source:
                offenders.append(path.as_posix())
        self.assertEqual(
            offenders, [],
            "Production code references a fixture policy. Fixtures must be loaded "
            "only from test code: " + ", ".join(offenders),
        )

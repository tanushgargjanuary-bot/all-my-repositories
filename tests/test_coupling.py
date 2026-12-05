"""Tests for the coupling locator: which pairs a hybrid may safely join.

The tool's job is to say "these two, not those two". A false positive here merges
a public product into a private one; a false negative only means a merge waits.
So the refusing tests matter more than the finding tests.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import coupling  # noqa: E402

HAS_GIT = shutil.which("git") is not None


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args],
                          capture_output=True, text=True, check=False)


def make_project(path: pathlib.Path, *, ci=False, body="# notes\n") -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "test")
    git(path, "branch", "-m", "main")
    (path / "notes.py").write_text(body, encoding="utf-8")
    if ci:
        (path / ".github" / "workflows").mkdir(parents=True)
        (path / ".github" / "workflows" / "ci.yml").write_text("name: ci\n",
                                                              encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "init")


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_a_named_repository_is_found(self):
        project = self.root / "app"
        project.mkdir()
        (project / "README.md").write_text(
            "see https://github.com/owner/tiny-lib for details\n", encoding="utf-8")
        hits = coupling.references(project, "tiny-lib")
        self.assertTrue(hits)
        self.assertIn("README.md", hits[0])

    def test_matching_is_case_insensitive(self):
        project = self.root / "app"
        project.mkdir()
        (project / "notes.json").write_text('{"dep": "TINY-LIB"}', encoding="utf-8")
        self.assertTrue(coupling.references(project, "tiny-lib"))

    def test_binary_and_vendor_folders_are_skipped(self):
        project = self.root / "app"
        (project / "node_modules").mkdir(parents=True)
        (project / "node_modules" / "x.md").write_text("tiny-lib", encoding="utf-8")
        (project / "logo.png").write_bytes(b"tiny-lib")
        (project / ".git").mkdir()
        (project / ".git" / "config").write_text("tiny-lib", encoding="utf-8")
        self.assertEqual(coupling.references(project, "tiny-lib"), [])

    def test_a_large_file_is_not_read(self):
        project = self.root / "app"
        project.mkdir()
        big = project / "huge.md"
        big.write_text("x" * 600_000, encoding="utf-8")
        self.assertEqual(coupling.references(project, "tiny-lib"), [])

    def test_an_unrelated_project_yields_nothing(self):
        project = self.root / "app"
        project.mkdir()
        (project / "README.md").write_text("nothing to see\n", encoding="utf-8")
        self.assertEqual(coupling.references(project, "tiny-lib"), [])


@unittest.skipUnless(HAS_GIT, "git is required")
class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_a_real_subtree_add_is_detected(self):
        donor = self.root / "tiny2"
        make_project(donor, body="def helper(): return 1\n")
        consumer = self.root / "app2"
        make_project(consumer)
        git(consumer, "subtree", "add", "--prefix", "vendor/tiny2", "../tiny2",
            "main", "--squash")
        found = coupling.vendored_copies(consumer)
        self.assertIn("vendor/tiny2", found)
        self.assertRegex(found["vendor/tiny2"], r"^[0-9a-f]{7,40}$")

    def test_a_plain_repository_has_no_vendored_copy(self):
        plain = self.root / "plain"
        make_project(plain)
        self.assertEqual(coupling.vendored_copies(plain), {})

    def test_a_folder_that_is_not_a_repository_does_not_crash(self):
        loose = self.root / "loose"
        loose.mkdir()
        self.assertEqual(coupling.vendored_copies(loose), {})


class PairFindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_a_declared_coupling_is_found_without_reading_files(self):
        for name in ("lib", "app"):
            (self.root / name).mkdir()
        manifest = {"projects": [
            {"path": "app", "coupled_with": "lib", "visibility": "public"}]}
        pairs = coupling.find_pairs(self.root, manifest, scan=False)
        self.assertEqual([(p.donor, p.consumer) for p in pairs], [("lib", "app")])
        self.assertIn("declared", pairs[0].evidence[0])

    def test_a_reference_is_found(self):
        (self.root / "lib").mkdir()
        (self.root / "app").mkdir()
        (self.root / "app" / "README.md").write_text("../lib is used here\n",
                                                    encoding="utf-8")
        pairs = coupling.find_pairs(self.root, {})
        self.assertTrue(any(p.donor == "lib" and p.consumer == "app" for p in pairs))

    def test_a_pair_with_no_evidence_is_not_listed(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        (self.root / "b" / "README.md").write_text("nothing\n", encoding="utf-8")
        self.assertEqual(coupling.find_pairs(self.root, {}), [])

    def test_hidden_and_vendor_folders_are_not_projects(self):
        (self.root / ".git").mkdir()
        (self.root / "node_modules").mkdir()
        (self.root / "lib").mkdir()
        self.assertEqual(coupling.find_pairs(self.root, {}, scan=False), [])


class RefusalTests(unittest.TestCase):
    def entry(self, name, **kw):
        base = {"path": name, "visibility": "public", "size_kb": 100}
        base.update(kw)
        return base

    def test_same_visibility_is_allowed(self):
        entries = {"lib": self.entry("lib"), "app": self.entry("app")}
        pair = coupling.Pair(donor="lib", consumer="app")
        self.assertEqual(coupling._refusals(pair, entries), [])

    def test_a_visibility_split_is_refused(self):
        entries = {"lib": self.entry("lib"),
                   "app": self.entry("app", visibility="private")}
        pair = coupling.Pair(donor="lib", consumer="app")
        reasons = coupling._refusals(pair, entries)
        self.assertTrue(any("visibility split" in r for r in reasons))

    def test_an_oversized_donor_is_refused(self):
        entries = {"lib": self.entry("lib", size_kb=200 * 1024),
                   "app": self.entry("app")}
        pair = coupling.Pair(donor="lib", consumer="app")
        self.assertTrue(any("over the 50 MB ceiling" in r
                            for r in coupling._refusals(pair, entries)))

    def test_a_public_product_with_its_own_ci_is_left_alone(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        donor = pathlib.Path(tmp.name) / "lib"
        (donor / ".github").mkdir(parents=True)
        pair = coupling.Pair(donor="lib", consumer="app")
        entries = {"lib": self.entry("lib"), "app": self.entry("app")}
        original = pathlib.Path.cwd()
        try:
            import os
            os.chdir(tmp.name)
            reasons = coupling._refusals(pair, entries)
        finally:
            os.chdir(original)
        self.assertTrue(any("own CI" in r for r in reasons))

    def test_a_refused_pair_gets_no_commands(self):
        pair = coupling.Pair(donor="lib", consumer="app",
                            refused=["visibility split"])
        result = coupling.plan(pair)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["commands"], [])

    def test_an_allowed_pair_gets_real_commands(self):
        pair = coupling.Pair(donor="lib", consumer="app")
        result = coupling.plan(pair)
        self.assertTrue(result["allowed"])
        self.assertIn("subtree add", " ".join(result["commands"]))
        self.assertIn("subtree pull", " ".join(result["commands"]))

    def test_the_plan_promises_nothing_was_changed(self):
        pair = coupling.Pair(donor="lib", consumer="app")
        self.assertIn("Nothing was changed", coupling.plan(pair)["note"])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_an_empty_workspace_is_a_real_result_not_an_error(self):
        self.assertEqual(coupling.main(["find", str(self.root)]), 3)

    def test_find_writes_json_when_asked(self):
        (self.root / "lib").mkdir()
        (self.root / "app").mkdir()
        (self.root / "app" / "README.md").write_text("../lib used\n", encoding="utf-8")
        out = self.root / "pairs.json"
        self.assertEqual(coupling.main(["find", str(self.root), "--json", str(out)]), 0)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data[0]["donor"], "lib")
        self.assertEqual(data[0]["verdict"], "candidate")

    def test_a_missing_directory_exits_two(self):
        self.assertEqual(coupling.main(["find", str(self.root / "nope")]), 2)

    def test_planning_an_uncoupled_pair_exits_three(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        self.assertEqual(coupling.main(["plan", str(self.root), "a", "b"]), 3)

    def test_a_corrupt_manifest_is_ignored(self):
        (self.root / "manifest.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(coupling.load_manifest(self.root), {})

    def test_a_manifest_that_is_not_an_object_is_ignored(self):
        (self.root / "manifest.json").write_text("[1, 2]", encoding="utf-8")
        self.assertEqual(coupling.load_manifest(self.root), {})


if __name__ == "__main__":
    unittest.main()

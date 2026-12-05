"""Tests for the workspace tool: one codebase view over separate repositories.

The point of the tool is that control comes from layout, not from shared history.
So the tests use real git repositories — created locally — rather than mocks: the
questions being asked ("is it dirty", "is it behind its remote") are questions
only git can answer.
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

import workspace  # noqa: E402

HAS_GIT = shutil.which("git") is not None


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args],
                          capture_output=True, text=True, check=False)


def make_repo(path: pathlib.Path, *, ci=True, agents=True) -> None:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "test")
    (path / "main.py").write_text("import requests\n", encoding="utf-8")
    if ci:
        (path / ".github" / "workflows").mkdir(parents=True)
        (path / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    if agents:
        (path / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "init")


@unittest.skipUnless(HAS_GIT, "git is required")
class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_finds_each_project_and_its_kind(self):
        make_repo(self.root / "alpha")
        (self.root / "loose").mkdir()
        (self.root / "loose" / "notes.txt").write_text("x", encoding="utf-8")
        projects = {p.name: p for p in workspace.discover(self.root)}
        self.assertEqual(projects["alpha"].kind, "git")
        self.assertEqual(projects["loose"].kind, "folder")

    def test_hidden_and_vendor_directories_are_skipped(self):
        make_repo(self.root / "alpha")
        for name in (".hidden", "node_modules", ".venv"):
            (self.root / name).mkdir()
        names = {p.name for p in workspace.discover(self.root)}
        self.assertEqual(names, {"alpha"})

    def test_a_folder_that_is_not_a_repo_is_flagged_not_crashed(self):
        (self.root / "loose").mkdir()
        project = workspace.discover(self.root)[0]
        self.assertTrue(any("not a git repository" in n for n in project.notes))

    def test_a_missing_agents_md_is_flagged(self):
        """An agent working in a project without rules will invent them."""
        make_repo(self.root / "alpha", agents=False)
        project = workspace.discover(self.root)[0]
        self.assertTrue(any("AGENTS.md" in n for n in project.notes))

    def test_dirty_state_is_detected(self):
        make_repo(self.root / "alpha")
        (self.root / "alpha" / "main.py").write_text("changed\n", encoding="utf-8")
        project = workspace.discover(self.root)[0]
        self.assertEqual(project.dirty_files, 1)

    def test_ci_and_agents_are_reported(self):
        make_repo(self.root / "alpha")
        make_repo(self.root / "beta", ci=False, agents=False)
        by_name = {p.name: p for p in workspace.discover(self.root)}
        self.assertTrue(by_name["alpha"].has_ci)
        self.assertFalse(by_name["beta"].has_ci)
        self.assertFalse(by_name["beta"].has_agents_md)

    def test_a_broken_repository_does_not_stop_the_scan(self):
        make_repo(self.root / "good")
        broken = self.root / "broken"
        broken.mkdir()
        (broken / ".git").write_text("this is not a git directory", encoding="utf-8")
        projects = {p.name: p for p in workspace.discover(self.root)}
        self.assertIn("good", projects)
        self.assertIn("broken", projects)


@unittest.skipUnless(HAS_GIT, "git is required")
class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_manifest_records_what_is_there(self):
        make_repo(self.root / "alpha")
        manifest = workspace.build_manifest(self.root)
        self.assertEqual([p["path"] for p in manifest["projects"]], ["alpha"])
        self.assertTrue((self.root / "manifest.json").is_file())

    def test_manifest_keeps_what_only_a_human_knows(self):
        """Regenerating must not wipe visibility, owner or notes."""
        make_repo(self.root / "alpha")
        workspace.build_manifest(self.root)
        path = self.root / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["projects"][0]["visibility"] = "private"
        data["projects"][0]["owner"] = "owner"
        data["projects"][0]["notes"] = "keep this"
        path.write_text(json.dumps(data), encoding="utf-8")

        workspace.build_manifest(self.root)
        again = json.loads(path.read_text(encoding="utf-8"))["projects"][0]
        self.assertEqual(again["visibility"], "private")
        self.assertEqual(again["notes"], "keep this")

    def test_declared_visibility_is_used(self):
        make_repo(self.root / "alpha")
        workspace.build_manifest(self.root)
        path = self.root / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["projects"][0]["visibility"] = "public"
        path.write_text(json.dumps(data), encoding="utf-8")
        projects, _ = workspace.status(self.root)
        self.assertEqual(projects[0].visibility, "public")

    def test_a_corrupt_manifest_does_not_prevent_status(self):
        make_repo(self.root / "alpha")
        (self.root / "manifest.json").write_text("{not json", encoding="utf-8")
        projects, _ = workspace.status(self.root)
        self.assertEqual(len(projects), 1)


@unittest.skipUnless(HAS_GIT, "git is required")
class AttentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def test_a_dirty_project_needs_attention(self):
        make_repo(self.root / "alpha")
        _, attention = workspace.status(self.root)
        self.assertTrue(attention)  # undeclared visibility counts
        (self.root / "alpha" / "main.py").write_text("x\n", encoding="utf-8")
        projects, attention = workspace.status(self.root)
        self.assertEqual(projects[0].dirty_files, 1)

    def test_a_clean_declared_project_does_not(self):
        make_repo(self.root / "alpha")
        workspace.build_manifest(self.root)
        path = self.root / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["projects"][0]["visibility"] = "private"
        path.write_text(json.dumps(data), encoding="utf-8")
        _, attention = workspace.status(self.root)
        self.assertFalse(attention)


class GrepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        for name in ("alpha", "beta"):
            (self.root / name).mkdir()
            (self.root / name / "main.py").write_text("import requests\n", encoding="utf-8")
        (self.root / "alpha" / ".git").mkdir()

    def test_finds_matches_in_every_project_with_attribution(self):
        hits = workspace.grep(self.root, r"import requests")
        self.assertEqual({h["project"] for h in hits}, {"alpha", "beta"})

    def test_skips_git_internals_and_binaries(self):
        (self.root / "alpha" / ".git" / "config").write_text("import requests\n",
                                                             encoding="utf-8")
        (self.root / "alpha" / "logo.png").write_bytes(b"\x89PNG import requests")
        hits = workspace.grep(self.root, r"import requests")
        self.assertFalse(any(".git" in h["path"] for h in hits))
        self.assertFalse(any(h["path"].endswith(".png") for h in hits))

    def test_a_bad_pattern_is_an_error_not_a_crash(self):
        with self.assertRaises(ValueError):
            workspace.grep(self.root, "([")


class OutputTests(unittest.TestCase):
    def test_the_table_names_the_things_that_matter(self):
        project = workspace.Project(name="a", path=pathlib.Path("/tmp/a"), kind="git")
        text = workspace.render_status([project], pathlib.Path("/tmp"))
        for column in ("dirty", "ahead/behind", "CI", "AGENTS.md", "visibility"):
            self.assertIn(column, text)

    def test_notes_are_visible_in_the_table(self):
        project = workspace.Project(name="a", path=pathlib.Path("/tmp/a"), kind="folder")
        project.notes.append("not a git repository")
        self.assertIn("not a git repository", workspace.render_status([project],
                                                                     pathlib.Path("/tmp")))


if __name__ == "__main__":
    unittest.main()

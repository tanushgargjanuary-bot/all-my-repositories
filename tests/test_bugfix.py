"""Tests for the bug-report pipeline: report in, brief out, restart consequence known.

The classification tests are the important ones. They mirror the rule Ultron's own
updater already enforces (`custom_jarvis/selfupdate.py`): action/plugin leaves are
staged live, core code needs a restart. A wrong answer here tells the owner a fix
is live when it is not, so the ambiguous cases are tested to fail safe.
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

import bugfix  # noqa: E402

HAS_GIT = shutil.which("git") is not None


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args],
                          capture_output=True, text=True, check=False)


class RedactionTests(unittest.TestCase):
    def test_api_keys_are_removed(self):
        text = bugfix.redact("key sk-abcdef0123456789abcdef here")
        self.assertNotIn("sk-abcdef0123456789abcdef", text)
        self.assertIn("here", text)

    def test_github_tokens_are_removed(self):
        self.assertNotIn("ghp_abcdefghijklmnop1234",
                         bugfix.redact("token ghp_abcdefghijklmnop1234"))

    def test_a_bearer_header_is_removed(self):
        self.assertNotIn("eyJhbGciOiJIUzI1",
                         bugfix.redact("Authorization: Bearer eyJhbGciOiJIUzI1"))

    def test_an_assignment_keeps_its_key_name_and_loses_its_value(self):
        text = bugfix.redact('api_key: "supersecretvalue"')
        self.assertIn("api_key", text)
        self.assertNotIn("supersecretvalue", text)

    def test_ordinary_text_is_untouched(self):
        text = "The window freezes when I say hello"
        self.assertEqual(bugfix.redact(text), text)


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.bugs = self.base / "bugs"

    def write(self, name, text):
        path = self.base / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_plain_text_report_becomes_a_numbered_file(self):
        source = self.write("r.txt", "# Mic does not hear me\nIt never listens.\n")
        report, path = bugfix.intake(self.bugs, source)
        self.assertEqual(report.id, "BUG-0001")
        self.assertTrue(path.is_file())
        self.assertIn("BUG-0001", path.read_text(encoding="utf-8"))

    def test_ids_increase_and_are_never_reused(self):
        first = self.write("a.txt", "first bug")
        second = self.write("b.txt", "second bug")
        bugfix.intake(self.bugs, first)
        report, _ = bugfix.intake(self.bugs, second)
        self.assertEqual(report.id, "BUG-0002")

    def test_a_json_report_keeps_its_fields(self):
        source = self.write("r.json", json.dumps({
            "title": "wrong app opens", "severity": "wrong-output",
            "symptom": "Spotify opens Steam", "steps": "say open spotify",
            "expected": "Spotify", "files": ["actions/app_launcher.py"]}))
        report, _ = bugfix.intake(self.bugs, source)
        self.assertEqual(report.severity, "wrong-output")
        self.assertEqual(report.files, ["actions/app_launcher.py"])

    def test_an_unknown_severity_is_marked_unknown_not_guessed(self):
        source = self.write("r.json", json.dumps({"title": "t", "symptom": "s",
                                                 "severity": "catastrophic"}))
        report, _ = bugfix.intake(self.bugs, source)
        self.assertEqual(report.severity, "unknown")

    def test_a_report_is_redacted_on_the_way_in(self):
        source = self.write("r.txt", "it broke. key sk-abcdef0123456789abcdef")
        _, path = bugfix.intake(self.bugs, source)
        self.assertNotIn("sk-abcdef0123456789abcdef", path.read_text(encoding="utf-8"))

    def test_an_empty_report_is_refused(self):
        source = self.write("r.txt", "   \n\n")
        with self.assertRaises(ValueError):
            bugfix.intake(self.bugs, source)

    def test_malformed_json_is_refused_with_a_reason(self):
        source = self.write("r.json", "{not json")
        with self.assertRaises(ValueError) as caught:
            bugfix.intake(self.bugs, source)
        self.assertIn("not valid JSON", str(caught.exception))

    def test_a_missing_report_is_refused(self):
        with self.assertRaises(ValueError):
            bugfix.intake(self.bugs, self.base / "nope.txt")

    def test_a_hostile_title_cannot_escape_the_folder(self):
        source = self.write("r.txt", "../../etc/passwd was overwritten")
        _, path = bugfix.intake(self.bugs, source)
        self.assertEqual(path.parent, self.bugs)
        self.assertNotIn("..", path.name)

    def test_the_stored_report_round_trips(self):
        source = self.write("r.json", json.dumps({
            "title": "t", "symptom": "s", "steps": "steps here",
            "expected": "e", "evidence": "trace", "files": ["a.py", "b.py"]}))
        report, path = bugfix.intake(self.bugs, source)
        again = bugfix.parse(path)
        self.assertEqual(again.id, report.id)
        self.assertEqual(again.files, ["a.py", "b.py"])
        self.assertEqual(again.steps, "steps here")

    def test_closing_records_the_outcome(self):
        source = self.write("r.txt", "it broke")
        report, path = bugfix.intake(self.bugs, source)
        bugfix.close(self.bugs, report.id, "guarded the empty transcript")
        again = bugfix.parse(path)
        self.assertEqual(again.status, "closed")
        self.assertIn("empty transcript", again.outcome)

    def test_an_unknown_id_names_what_exists(self):
        source = self.write("r.txt", "it broke")
        bugfix.intake(self.bugs, source)
        with self.assertRaises(ValueError) as caught:
            bugfix.find(self.bugs, "BUG-9999")
        self.assertIn("BUG-0001", str(caught.exception))

    def test_listing_an_empty_inbox_is_an_empty_list(self):
        self.assertEqual(bugfix.list_reports(self.bugs), [])


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.bugs = self.base / "bugs"
        source = self.base / "r.json"
        source.write_text(json.dumps({
            "title": "restart asked for a plugin change", "severity": "wrong-output",
            "symptom": "only actions/x.py changed", "files": ["actions/x.py"]}),
            encoding="utf-8")
        self.report, _ = bugfix.intake(self.bugs, source)

    def test_the_brief_is_self_contained(self):
        text = bugfix.brief(self.bugs, self.report.id)
        for needed in ("no chat history", self.report.id, "actions/x.py",
                       "Definition of done"):
            self.assertIn(needed, text)

    def test_the_brief_carries_the_rule_that_breaks_worker_threads(self):
        self.assertIn("QWidget", bugfix.brief(self.bugs, self.report.id))

    def test_the_brief_tells_the_agent_how_to_report_the_restart_cost(self):
        self.assertIn("classify", bugfix.brief(self.bugs, self.report.id))

    def test_a_brief_for_an_unknown_bug_raises(self):
        with self.assertRaises(ValueError):
            bugfix.brief(self.bugs, "BUG-0042")


class ClassificationTests(unittest.TestCase):
    def test_an_action_file_needs_no_restart(self):
        result = bugfix.classify_changes(["actions/open_app.py"])
        self.assertEqual(result["verdict"], "hot")
        self.assertFalse(result["requires_restart"])
        self.assertEqual(result["exit_code"], 0)

    def test_a_plugin_file_needs_no_restart(self):
        self.assertEqual(bugfix.classify_changes(["plugins/x.py"])["verdict"], "hot")

    def test_core_code_needs_a_restart(self):
        result = bugfix.classify_changes(["custom_jarvis/selfupdate.py"])
        self.assertEqual(result["verdict"], "restart")
        self.assertEqual(result["exit_code"], 4)

    def test_main_and_ui_count_as_core(self):
        for name in ("main.py", "ui.py", "core/brain.py"):
            self.assertEqual(bugfix.classify_changes([name])["verdict"], "restart", name)

    def test_data_only_is_reloaded_live(self):
        result = bugfix.classify_changes(["config/skills.json"])
        self.assertEqual(result["verdict"], "reload")
        self.assertFalse(result["requires_restart"])

    def test_a_mixed_change_needs_a_restart(self):
        result = bugfix.classify_changes(["actions/a.py", "core/b.py"])
        self.assertTrue(result["requires_restart"])

    def test_an_unrecognised_file_fails_safe_to_restart(self):
        """Telling the owner "no restart needed" and being wrong is the worse error."""
        self.assertEqual(bugfix.classify_changes(["mystery.bin"])["verdict"], "restart")

    def test_windows_paths_are_understood(self):
        self.assertEqual(bugfix.classify_changes(["actions\\foo.py"])["verdict"], "hot")

    def test_no_files_is_not_an_update(self):
        result = bugfix.classify_changes([])
        self.assertEqual(result["verdict"], "nothing")
        self.assertFalse(result["requires_restart"])


@unittest.skipUnless(HAS_GIT, "git is required")
class RealRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = pathlib.Path(self.tmp.name)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "test")
        for name in ("actions/foo.py", "core/bar.py"):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text("x = 1\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")

    def test_the_leading_space_of_a_changed_path_is_kept(self):
        """A stripped porcelain line silently renames actions/x.py to ction/x.py."""
        (self.repo / "actions" / "foo.py").write_text("x = 2\n", encoding="utf-8")
        self.assertEqual(bugfix.changed_files(self.repo), ["actions/foo.py"])

    def test_a_new_untracked_file_is_included(self):
        (self.repo / "actions" / "new.py").write_text("y = 1\n", encoding="utf-8")
        self.assertEqual(bugfix.changed_files(self.repo), ["actions/new.py"])

    def test_changes_since_a_base_are_found(self):
        base = git(self.repo, "rev-parse", "--short", "HEAD").stdout.strip()
        (self.repo / "core" / "bar.py").write_text("x = 3\n", encoding="utf-8")
        git(self.repo, "commit", "-qam", "change")
        self.assertEqual(bugfix.changed_files(self.repo, base), ["core/bar.py"])

    def test_a_clean_tree_has_no_changes(self):
        self.assertEqual(bugfix.changed_files(self.repo), [])

    def test_the_parse_check_finds_a_syntax_error(self):
        (self.repo / "actions" / "bad.py").write_text("def broken(:\n", encoding="utf-8")
        result = bugfix.parse_check(self.repo)
        self.assertFalse(result["ok"])
        self.assertTrue(result["broken"])

    def test_the_parse_check_counts_good_modules(self):
        result = bugfix.parse_check(self.repo)
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["count"], 2)

    def test_classification_of_a_real_leaf_change(self):
        (self.repo / "actions" / "foo.py").write_text("x = 5\n", encoding="utf-8")
        result = bugfix.classify_changes(bugfix.changed_files(self.repo))
        self.assertEqual(result["verdict"], "hot")

    def test_a_repository_that_is_not_a_repository_is_not_a_crash(self):
        other = pathlib.Path(self.tmp.name) / "not-repo"
        other.mkdir()
        self.assertEqual(bugfix.changed_files(other), [])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = pathlib.Path(self.tmp.name)
        self.bugs = self.base / "bugs"
        self.source = self.base / "r.txt"
        self.source.write_text("# it broke\nagain\n", encoding="utf-8")

    def test_intake_command_reports_the_id(self):
        self.assertEqual(bugfix.main(["intake", str(self.bugs), str(self.source)]), 0)

    def test_listing_an_empty_inbox_exits_three(self):
        self.assertEqual(bugfix.main(["list", str(self.bugs)]), 3)

    def test_listing_a_known_report_lists_it(self):
        bugfix.main(["intake", str(self.bugs), str(self.source)])
        self.assertEqual(bugfix.main(["list", str(self.bugs)]), 0)

    def test_a_bad_report_exits_two(self):
        empty = self.base / "empty.txt"
        empty.write_text("  ", encoding="utf-8")
        self.assertEqual(bugfix.main(["intake", str(self.bugs), str(empty)]), 2)

    def test_classify_of_a_clean_tree_exits_zero(self):
        repo = self.base / "repo"
        (repo / "actions").mkdir(parents=True)
        (repo / "actions" / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(bugfix.main(["classify", str(repo)]), 0)


if __name__ == "__main__":
    unittest.main()

"""Tests for the capability tracker.

The tracker exists so a video script can say "we removed X" and be right. So the
tests care about two properties above all:

1. it derives capabilities from **files**, never from a README or a maintained list;
2. `compare` and `narrate` report **only** what the snapshots show — no invented
   reasons ("removed because it was buggy" is exactly the kind of confident
   nonsense that must be impossible).
"""
import json
import pathlib
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import capability_tracker as ct  # noqa: E402


def make_tree(root: pathlib.Path) -> None:
    (root / "actions").mkdir(parents=True)
    (root / "plugins").mkdir(parents=True)
    (root / "actions" / "youtube_video.py").write_text(
        '"""Summarise a YouTube video by transcript."""\n', encoding="utf-8")
    (root / "actions" / "reminder.py").write_text(
        '"""Set reminders down to the second."""\n', encoding="utf-8")
    (root / "plugins" / "home_assistant.py").write_text(
        '"""Control Tuya bulbs."""\n', encoding="utf-8")
    # A private helper is not a capability.
    (root / "actions" / "_shared.py").write_text('"""internal."""\n', encoding="utf-8")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        make_tree(self.root)

    def test_capabilities_come_from_files(self):
        snap = ct.snapshot(self.root)
        keys = {c["key"] for c in snap["capabilities"]}
        self.assertEqual(keys, {"actions:youtube_video", "actions:reminder",
                                "plugins:home_assistant"})

    def test_private_helpers_are_not_capabilities(self):
        snap = ct.snapshot(self.root)
        self.assertNotIn("actions:_shared", {c["key"] for c in snap["capabilities"]})

    def test_the_docstring_becomes_the_description(self):
        snap = ct.snapshot(self.root)
        by_key = {c["key"]: c for c in snap["capabilities"]}
        self.assertIn("YouTube", by_key["actions:youtube_video"]["detail"])

    def test_a_readme_is_never_consulted(self):
        """Capabilities must come from code. A README is a claim, not evidence."""
        (self.root / "README.md").write_text(
            "# Product\n\n- can fly\n- can predict the future\n", encoding="utf-8")
        snap = ct.snapshot(self.root)
        names = {c["name"] for c in snap["capabilities"]}
        self.assertNotIn("can fly", names)
        self.assertEqual(len(snap["capabilities"]), 3)

    def test_missing_folders_are_reported_not_invented(self):
        empty = self.root / "empty"
        empty.mkdir()
        snap = ct.snapshot(empty)
        self.assertEqual(snap["capabilities"], [])
        self.assertEqual(snap["scanned_folders"], [])

    def test_manifest_entries_are_supported_for_things_code_cannot_express(self):
        manifest = self.root / "caps.json"
        manifest.write_text(json.dumps({"capabilities": [
            {"key": "voice:hands_free", "name": "hands-free talking"}]}), encoding="utf-8")
        snap = ct.snapshot(self.root, manifest=manifest)
        self.assertIn("voice:hands_free", {c["key"] for c in snap["capabilities"]})

    def test_a_broken_python_file_does_not_break_the_snapshot(self):
        (self.root / "actions" / "broken.py").write_text("def (:\n", encoding="utf-8")
        snap = ct.snapshot(self.root)
        self.assertEqual(len(snap["capabilities"]), 3)


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        make_tree(self.root)
        self.before = ct.snapshot(self.root)

    def test_a_removed_file_is_a_removed_capability(self):
        (self.root / "actions" / "youtube_video.py").unlink()
        after = ct.snapshot(self.root)
        diff = ct.compare(self.before, after)
        self.assertEqual([c["key"] for c in diff["removed"]], ["actions:youtube_video"])
        self.assertEqual(diff["counts"]["added"], 0)

    def test_an_added_file_is_an_added_capability(self):
        (self.root / "actions" / "media_player.py").write_text(
            '"""Play a video on the HUD."""\n', encoding="utf-8")
        diff = ct.compare(self.before, ct.snapshot(self.root))
        self.assertEqual([c["key"] for c in diff["added"]], ["actions:media_player"])

    def test_a_changed_description_is_reported(self):
        (self.root / "actions" / "reminder.py").write_text(
            '"""Set reminders, now with repeats."""\n', encoding="utf-8")
        diff = ct.compare(self.before, ct.snapshot(self.root))
        self.assertEqual([c["key"] for c in diff["changed"]], ["actions:reminder"])

    def test_narration_states_what_changed_and_invents_no_cause(self):
        """The sentence must not say WHY. The snapshot does not know why."""
        (self.root / "actions" / "youtube_video.py").unlink()
        lines = ct.narrate(ct.compare(self.before, ct.snapshot(self.root)),
                           product="Ultron")
        text = " ".join(lines)
        self.assertIn("no longer has youtube_video", text)
        for forbidden in ("because", "bug", "broken", "crash", "deprecated",
                          "removed for", "no longer supported due"):
            self.assertNotIn(forbidden, text.lower(),
                             f"narration invented a cause: {forbidden!r}")

    def test_no_change_says_so(self):
        diff = ct.compare(self.before, self.before)
        self.assertEqual(ct.narrate(diff, product="Ultron"),
                         ["No capability changes in Ultron: 3 capabilities unchanged"])

    def test_snapshots_with_a_different_schema_are_refused(self):
        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"schema_version": 99, "capabilities": []}),
                       encoding="utf-8")
        with self.assertRaises(ValueError):
            ct.load(bad)


class RealProjectTests(unittest.TestCase):
    """Runs against a synthetic copy of Ultron's layout, not a live checkout."""

    def test_a_removed_action_is_detected_on_a_larger_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "actions").mkdir()
            for i in range(40):
                (root / "actions" / f"tool_{i}.py").write_text(
                    textwrap.dedent(f'"""Tool number {i}."""\n'), encoding="utf-8")
            before = ct.snapshot(root)
            (root / "actions" / "tool_7.py").unlink()
            (root / "actions" / "tool_41.py").write_text(
                '"""A new tool."""\n', encoding="utf-8")
            diff = ct.compare(before, ct.snapshot(root))
        self.assertEqual([c["key"] for c in diff["removed"]], ["actions:tool_7"])
        self.assertEqual([c["key"] for c in diff["added"]], ["actions:tool_41"])


if __name__ == "__main__":
    unittest.main()

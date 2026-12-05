"""Tests for requirements-dev.txt: the pin file must be installable and honest.

These exist because a local dry-run said "valid" while CI failed: the sandbox already
had ruff installed, so pip short-circuited, and a comment inside a backslash
continuation made pip ignore every hash. The only reliable test runs pip in a venv.
"""
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PINS = ROOT / "requirements-dev.txt"


class TheFileIsWellFormedTests(unittest.TestCase):
    def test_it_exists(self):
        self.assertTrue(PINS.is_file(), "requirements-dev.txt is the CI pin file")

    def test_every_requirement_has_at_least_one_hash(self):
        text = PINS.read_text(encoding="utf-8")
        requirements = [line for line in text.splitlines()
                        if line and not line.startswith(("#", " ", "\t"))]
        self.assertTrue(requirements, "the file pins at least one tool")
        for line in requirements:
            self.assertIn("==", line, f"unpinned requirement: {line}")
        hashes = re.findall(r"--hash=sha256:[0-9a-f]{64}", text)
        self.assertGreaterEqual(len(hashes), len(requirements))

    def test_no_comment_sits_inside_a_continuation(self):
        """A '#' ends pip's logical line, silently dropping the hashes after it."""
        lines = PINS.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.rstrip().endswith("\\"):
                following = lines[index + 1] if index + 1 < len(lines) else ""
                self.assertFalse(following.strip().startswith("#"),
                                 f"comment inside a continuation after line {index + 1}")

    def test_every_hash_is_64_hex(self):
        text = PINS.read_text(encoding="utf-8")
        for digest in re.findall(r"--hash=sha256:(\S+)", text):
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


class ThePinsActuallyInstallTests(unittest.TestCase):
    def test_pip_installs_from_the_pin_file_in_a_clean_environment(self):
        """The only test that proves the file works, because it starts empty."""
        with tempfile.TemporaryDirectory() as tmp:
            venv = pathlib.Path(tmp) / "venv"
            created = subprocess.run([sys.executable, "-m", "venv", str(venv)],
                                     capture_output=True, text=True, check=False)
            if created.returncode != 0:
                self.skipTest("cannot create a venv here")
            pip = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            done = subprocess.run(
                [str(pip), "-m", "pip", "install", "--disable-pip-version-check",
                 "--require-hashes", "--only-binary=:all:", "-r", str(PINS)],
                capture_output=True, text=True, check=False, timeout=900)
            self.assertEqual(done.returncode, 0,
                             "pip refused the pin file:\n" + (done.stderr or "")[-2000:])


if __name__ == "__main__":
    unittest.main()

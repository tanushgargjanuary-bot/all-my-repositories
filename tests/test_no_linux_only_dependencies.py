"""Guard: the converter must not depend on Linux-only tools.

The owner works on Windows as well as Arch. A regression here does not show up
as a crash — it shows up as a feature that quietly stops working on one of the
two systems, which is worse. These checks are cheap and permanent.

They are static: they read the source, so they hold even on a machine where the
Linux tools happen to be installed.
"""
import ast
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

PRODUCTION = [
    ROOT / "src" / "odp_core" / "debconvert.py",
    ROOT / "src" / "odp_core" / "ararchive.py",
    ROOT / "src" / "odp_core" / "converter_web.py",
    ROOT / "tools" / "analyze_deb.py",
]

# Commands that only exist on a Linux host with dpkg installed.
LINUX_ONLY = {"dpkg-deb", "dpkg", "ar", "bsdtar", "pacman", "makepkg"}


def _strings(path: pathlib.Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)]


class NoLinuxOnlyDependencyTests(unittest.TestCase):
    def test_no_linux_only_command_is_invoked(self):
        for path in PRODUCTION:
            with self.subTest(file=path.name):
                literals = _strings(path)
                called = {lit for lit in literals if lit in LINUX_ONLY}
                if path.name == "analyze_deb.py":
                    # dpkg-deb and ar are allowed there only as a fallback, and
                    # the fallback must be guarded by shutil.which. Proving that
                    # statically is not worth the complexity; the runtime tests
                    # in test_windows_compat.py hide those tools and still pass.
                    continue
                self.assertEqual(called, set(),
                                 f"{path.name} refers to Linux-only commands: {called}")

    def test_the_reader_and_writer_never_shell_out(self):
        """Conversion must not depend on a command that is missing on Windows.

        ``ararchive`` is the one exception, and only for an optional zstd
        fallback when neither the Python module nor the shared library exists.
        """
        for name in ("debconvert.py", "converter_web.py"):
            source = (ROOT / "src" / "odp_core" / name).read_text(encoding="utf-8")
            self.assertNotIn("subprocess", source,
                             f"{name} should not shell out; it must work on Windows")

    def test_the_only_shell_out_in_the_reader_is_the_optional_zstd_fallback(self):
        source = (ROOT / "src" / "odp_core" / "ararchive.py").read_text(encoding="utf-8")
        for line in source.splitlines():
            if "subprocess.run" in line:
                context = source[max(0, source.index(line) - 400):source.index(line)]
                self.assertIn("zstd", context.lower(),
                              "unexpected shell-out in ararchive.py")

    def test_no_posix_only_paths_are_hardcoded(self):
        """An embedded /tmp or /usr/bin path breaks or lies on Windows."""
        offenders = []
        for path in PRODUCTION:
            for literal in _strings(path):
                if literal.startswith("/tmp/"):
                    offenders.append((path.name, literal))
        self.assertEqual(offenders, [],
                         "hardcoded POSIX paths: " + repr(offenders))

    def test_batch_files_keep_windows_line_endings(self):
        """cmd.exe misreads a .bat with bare LF, so the checkout must get CRLF.

        Measuring the bytes on disk would test the developer's git settings, not
        the repository: with ``core.autocrlf`` off the checkout is LF even though
        the committed blob and the attributes are right. The property that
        matters is "git will give a Windows checkout CRLF", so that is what is
        checked.
        """
        attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("*.bat text eol=crlf", attributes)
        batch = ROOT / "tools" / "windows" / "start-converter.bat"
        self.assertTrue(batch.is_file(), "the Windows launcher is missing")

        def git(*args):
            return subprocess.run(["git", "-C", str(ROOT), *args],
                                  capture_output=True, text=True, check=False)

        if git("rev-parse", "--git-dir").returncode != 0:
            self.skipTest("not a git checkout")
        attr = git("check-attr", "eol", str(batch.relative_to(ROOT)))
        self.assertIn("eol: crlf", attr.stdout)
        info = git("ls-files", "--eol", str(batch.relative_to(ROOT)))
        # "--eol" reports e.g. "i/lf w/lf attr/text eol=crlf": the last field is
        # the promise git makes to the next checkout.
        self.assertIn("eol=crlf", info.stdout)


if __name__ == "__main__":
    unittest.main()

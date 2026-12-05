"""Windows compatibility guarantees.

The owner hops between Windows and Arch. These tests pin the behaviours that
used to depend on Linux-only tools or on POSIX file permissions, so a Windows
run cannot quietly produce a package that Arch refuses to install properly.

Nothing here needs Windows: the point is that the same code path is exercised
with the external tools hidden, which is exactly what a Windows machine looks
like to Python.
"""
import io
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import analyze_deb  # noqa: E402
from odp_core import ararchive, debconvert  # noqa: E402

HAS_DPKG = shutil.which("dpkg-deb") is not None


def build_deb(tmp: pathlib.Path, *, compression: str | None = None) -> pathlib.Path:
    pkg = tmp / "pkg"
    (pkg / "DEBIAN").mkdir(parents=True)
    (pkg / "usr" / "bin").mkdir(parents=True)
    (pkg / "DEBIAN" / "control").write_text(
        "Package: winapp\nVersion: 2.1\nArchitecture: amd64\n"
        "Maintainer: x <x@example.com>\nDepends: libc6\nDescription: fixture\n",
        encoding="utf-8")
    postinst = pkg / "DEBIAN" / "postinst"
    postinst.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    postinst.chmod(0o755)
    launch = pkg / "usr" / "bin" / "winapp"
    launch.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launch.chmod(0o755)
    out = tmp / "winapp.deb"
    cmd = ["dpkg-deb"]
    if compression:
        cmd.append(f"-Z{compression}")
    subprocess.run(cmd + ["--build", str(pkg), str(out)], check=True, capture_output=True)
    return out


class ArReaderTests(unittest.TestCase):
    """The pure-Python ar reader is what makes Windows possible at all."""

    def test_reads_a_debian_package_without_any_external_tool(self):
        if not HAS_DPKG:
            self.skipTest("dpkg-deb needed to build the fixture")
        tmp = pathlib.Path(self.mkstemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        data = build_deb(tmp).read_bytes()
        found = ararchive.read_member(data, "control.tar")
        self.assertIsNotNone(found)
        name, payload = found
        self.assertTrue(name.startswith("control.tar"))
        with tarfile.open(fileobj=io.BytesIO(ararchive.decompress_if_needed(name, payload))) as tar:
            names = tar.getnames()
        self.assertIn("./control", names)

    def mkstemp(self) -> str:
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        return handle.name

    def test_rejects_bytes_that_are_not_an_archive(self):
        with self.assertRaises(ararchive.ArError):
            ararchive.members(b"<html>not a package</html>" * 10)

    def test_rejects_a_member_that_runs_past_the_end_of_the_file(self):
        """A truncated download must be an error, never a half-read payload."""
        header = b"!<arch>\n" + b"control.tar\0" + b"0" * 44 + b"9999999" + b"`\n"
        with self.assertRaises(ararchive.ArError):
            ararchive.members(header)

    def test_rejects_a_corrupt_header(self):
        blob = b"!<arch>\n" + b"x" * 58 + b"XX"
        with self.assertRaises(ararchive.ArError):
            ararchive.members(blob)

    def test_handles_gnu_long_names(self):
        """Debian uses the GNU string table for long member names."""
        def header(name: bytes, size: bytes) -> bytes:
            field = name.ljust(16, b" ")
            assert len(field) == 16
            body = (field + b"0" * 12 + b"0" * 6 + b"0" * 6 + b"0" * 8
                    + size.rjust(10, b" ") + b"`\n")
            assert len(body) == 60, len(body)
            return body

        table = b"control.tar.gz/\n"
        blob = (b"!<arch>\n" + header(b"//", b"16") + table
                + header(b"/0", b"3") + b"abc")
        found = ararchive.members(blob)
        self.assertIn("control.tar.gz", [m.name for m in found])
        self.assertEqual(ararchive.read_member(blob, "control.tar")[1], b"abc")


class AnalyzerWithoutLinuxToolsTests(unittest.TestCase):
    """Nothing may require dpkg, ar or zstd: Windows has none of them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        if not HAS_DPKG:
            self.skipTest("dpkg-deb needed to build the fixture")

    def _hide(self, names):
        real = shutil.which
        patch = mock.patch.object(
            analyze_deb.shutil, "which",
            lambda name, *a, **k: None if name in names else real(name, *a, **k))
        patch.start()
        self.addCleanup(patch.stop)

    def test_reads_a_package_with_dpkg_and_ar_hidden(self):
        deb = build_deb(self.root, compression="gzip")
        self._hide({"dpkg-deb", "dpkg", "ar"})
        report = analyze_deb.analyze(deb)
        self.assertEqual(report.package, "winapp")
        self.assertEqual(report.version, "2.1")
        self.assertEqual(report.maintainer_scripts, ["postinst"])
        self.assertIn("usr/bin/winapp", report.executables)

    def test_reads_a_zstd_package_with_dpkg_and_ar_hidden(self):
        deb = build_deb(self.root, compression="zstd")
        self._hide({"dpkg-deb", "dpkg", "ar"})
        report = analyze_deb.analyze(deb)
        self.assertEqual(report.package, "winapp")

    def test_extraction_works_with_dpkg_and_ar_hidden(self):
        deb = build_deb(self.root, compression="gzip")
        self._hide({"dpkg-deb", "dpkg", "ar"})
        dest = self.root / "out"
        analyze_deb.analyze(deb, extract_to=dest)
        self.assertTrue((dest / "usr" / "bin" / "winapp").is_file())


class WindowsPermissionTests(unittest.TestCase):
    """Windows has no executable bit, so the archiver must state modes itself."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        if not HAS_DPKG:
            self.skipTest("dpkg-deb needed to build the fixture")
        self.deb = build_deb(self.root, compression="gzip")

    def _convert(self, tag: str = "out") -> pathlib.Path:
        result = debconvert.build_arch_package(
            self.deb, self.root / tag, deb_analyze=analyze_deb.analyze)
        return pathlib.Path(result.output)

    def test_launcher_is_executable_even_when_the_host_reports_0644(self):
        """A 0644 launcher installs but cannot run: the classic Windows trap."""
        import os as os_module
        import stat as stat_module

        real_stat = os_module.stat

        class FakeStat:
            """Wraps a real stat result but reports no executable bits."""

            def __init__(self, real):
                self._real = real

            def __getattr__(self, item):
                return getattr(self._real, item)

            @property
            def st_mode(self):
                # Windows keeps the file *type* bits but has no executable bit:
                # every file comes back as 0644, every directory as 0777.
                kind = stat_module.S_IFMT(self._real.st_mode)
                return kind | (0o777 if stat_module.S_ISDIR(self._real.st_mode) else 0o644)

        def fake_stat(path, *a, **k):
            return FakeStat(real_stat(path, *a, **k))

        # Path.is_file() and Path.stat() both end up here.
        with mock.patch.object(os_module, "stat", fake_stat):
            output = self._convert()
        with tarfile.open(output) as tar:
            mode = tar.getmember("usr/bin/winapp").mode
        self.assertEqual(mode & 0o777, 0o755)

    def test_the_same_package_converts_to_identical_bytes(self):
        """Reproducibility, which a wall-clock build stamp used to break."""
        first = self._convert("first").read_bytes()
        second = self._convert("second").read_bytes()
        self.assertEqual(first, second)

    def test_source_date_epoch_sets_the_build_stamp(self):
        with mock.patch.dict("os.environ", {"SOURCE_DATE_EPOCH": "1700000000"}):
            output = self._convert()
        with tarfile.open(output) as tar:
            info = tar.extractfile(".PKGINFO").read().decode()
        self.assertIn("builddate = 1700000000", info)


if __name__ == "__main__":
    unittest.main()

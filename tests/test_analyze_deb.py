"""Tests for the read-only .deb analyzer used for TLauncher on Arch.

A tiny real .deb is built with dpkg-deb when available; otherwise the tests that
need one are skipped. The analyzer must never execute package contents.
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

import analyze_deb  # noqa: E402

HAS_DPKG = shutil.which("dpkg-deb") is not None


def build_fixture_deb(tmp: pathlib.Path) -> pathlib.Path:
    pkg = tmp / "pkg"
    (pkg / "DEBIAN").mkdir(parents=True)
    (pkg / "usr" / "bin").mkdir(parents=True)
    (pkg / "usr" / "share" / "applications").mkdir(parents=True)
    (pkg / "opt" / "tlauncher").mkdir(parents=True)
    (pkg / "DEBIAN" / "control").write_text(
        "Package: tlauncher\nVersion: 1.0.0\nArchitecture: amd64\n"
        "Maintainer: Example <x@example.com>\n"
        "Depends: default-jre, libgtk-3-0\nDescription: fixture\n", encoding="utf-8")
    launcher = pkg / "usr" / "bin" / "tlauncher"
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)
    (pkg / "opt" / "tlauncher" / "TLauncher.jar").write_text("x", encoding="utf-8")
    (pkg / "usr" / "share" / "applications" / "tlauncher.desktop").write_text(
        "[Desktop Entry]\nName=TLauncher\nExec=tlauncher\n", encoding="utf-8")
    postinst = pkg / "DEBIAN" / "postinst"
    postinst.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    postinst.chmod(0o755)
    out = tmp / "tlauncher_1.0.0_amd64.deb"
    subprocess.run(["dpkg-deb", "--build", str(pkg), str(out)],
                   check=True, capture_output=True)
    return out


@unittest.skipUnless(HAS_DPKG, "dpkg-deb is required to build a fixture package")
class AnalyzeDebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.deb = build_fixture_deb(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_control_fields_and_dependencies(self):
        report = analyze_deb.analyze(self.deb)
        self.assertEqual(report.package, "tlauncher")
        self.assertEqual(report.version, "1.0.0")
        self.assertEqual(report.architecture, "amd64")
        self.assertIn("default-jre", report.depends)
        self.assertIn("libgtk-3-0", report.depends)

    def test_finds_launchers_and_flags_maintainer_scripts(self):
        report = analyze_deb.analyze(self.deb)
        joined = " ".join(report.executables + report.desktop_entries + report.launchers)
        self.assertIn("tlauncher.desktop", joined)
        self.assertIn("TLauncher.jar", joined)
        self.assertTrue(any("postinst" in w for w in report.warnings))

    def test_flags_maintainer_scripts_in_a_zstd_built_package(self):
        """Ubuntu 24.04's dpkg-deb builds zstd members by default.

        Python has no zstd module here, so the raw-archive fallback cannot read
        those members. Reporting "no maintainer scripts" would be a false
        all-clear; the analyzer must still see them.
        """
        pkg = self.root / "zpkg"
        (pkg / "DEBIAN").mkdir(parents=True)
        (pkg / "usr" / "bin").mkdir(parents=True)
        (pkg / "DEBIAN" / "control").write_text(
            "Package: zt\nVersion: 1.0\nArchitecture: amd64\n"
            "Maintainer: x <x@example.com>\nDescription: t\n", encoding="utf-8")
        postinst = pkg / "DEBIAN" / "postinst"
        postinst.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        postinst.chmod(0o755)
        (pkg / "usr" / "bin" / "zt").write_text("#!/bin/sh\n", encoding="utf-8")
        out = self.root / "zt.deb"
        build = subprocess.run(
            ["dpkg-deb", "-Zzstd", "--build", str(pkg), str(out)],
            capture_output=True, check=False)
        if build.returncode != 0:
            self.skipTest("this dpkg-deb cannot build zstd packages")
        report = analyze_deb.analyze(out)
        self.assertEqual(report.maintainer_scripts, ["postinst"])

    def test_zstd_package_without_any_zstd_reader_fails_with_a_clear_message(self):
        """No zstd module, no libzstd, no zstd command: say so, never guess.

        A silent empty result would be a false all-clear about install scripts.
        """
        from unittest import mock
        pkg = self.root / "zpkg2"
        (pkg / "DEBIAN").mkdir(parents=True)
        (pkg / "usr" / "bin").mkdir(parents=True)
        (pkg / "DEBIAN" / "control").write_text(
            "Package: zt2\nVersion: 1.0\nArchitecture: amd64\n"
            "Maintainer: x <x@example.com>\nDescription: t\n", encoding="utf-8")
        postinst = pkg / "DEBIAN" / "postinst"
        postinst.write_text("#!/bin/sh\n", encoding="utf-8")
        postinst.chmod(0o755)
        (pkg / "usr" / "bin" / "zt").write_text("#!/bin/sh\n", encoding="utf-8")
        out = self.root / "zt2.deb"
        build = subprocess.run(["dpkg-deb", "-Zzstd", "--build", str(pkg), str(out)],
                               capture_output=True, check=False)
        if build.returncode != 0:
            self.skipTest("this dpkg-deb cannot build zstd packages")
        real_which = shutil.which
        with mock.patch.object(analyze_deb.ararchive, "_load_libzstd", lambda: None), \
                mock.patch.object(
                    analyze_deb.shutil, "which",
                    lambda name, *a, **k: None if name in {"zstd", "dpkg-deb"}
                    else real_which(name, *a, **k)):
            with self.assertRaisesRegex(RuntimeError, "zstd"):
                analyze_deb.analyze(out)

    def test_never_executes_package_contents(self):
        # Replace the "launcher" with a canary that would create a file if run.
        pkg = self.root / "pkg"
        canary = pkg / "usr" / "bin" / "tlauncher"
        marker = self.root / "EXECUTED"
        canary.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
        canary.chmod(0o755)
        deb = self.root / "canary.deb"
        subprocess.run(["dpkg-deb", "--build", str(pkg), str(deb)], check=True, capture_output=True)
        analyze_deb.analyze(deb)
        self.assertFalse(marker.exists(), "analyzer must not run package payloads")

    def test_extract_refuses_non_empty_destination(self):
        dest = self.root / "out"
        dest.mkdir()
        (dest / "existing.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            analyze_deb.analyze(self.deb, extract_to=dest)

    def test_extract_contains_expected_files(self):
        dest = self.root / "out"
        report = analyze_deb.analyze(self.deb, extract_to=dest)
        self.assertEqual(report.extracted_to, str(dest.resolve()))
        self.assertTrue((dest / "usr" / "bin" / "tlauncher").is_file())

    def test_rendered_report_gives_a_concrete_route(self):
        """No vague advice: name the actual commands, including the parked one."""
        text = analyze_deb.render(analyze_deb.analyze(self.deb))
        self.assertIn("pacman -U", text)
        self.assertIn("convert-deb", text)
        # DistroBridge is parked, so it may be listed as an aside, but the
        # converting route must come first: it is the one recommended today.
        self.assertLess(text.index("convert-deb"), text.index("distrobridge")
                        if "distrobridge" in text else len(text))

    def test_rejects_a_file_that_is_not_a_deb(self):
        bad = self.root / "bad.deb"
        bad.write_text("not a package", encoding="utf-8")
        with self.assertRaises((RuntimeError, ValueError, OSError)):
            analyze_deb.analyze(bad)

    def test_json_report_is_written(self):
        out = self.root / "report.json"
        code = analyze_deb.main([str(self.deb), "--json", str(out)])
        self.assertEqual(code, 0)
        data = json.loads(out.read_text())
        self.assertEqual(data["package"], "tlauncher")


if __name__ == "__main__":
    unittest.main()

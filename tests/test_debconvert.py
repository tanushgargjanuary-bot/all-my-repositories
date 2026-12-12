"""Tests for the Debian -> Arch converter and its self-hosted web UI."""

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import analyze_deb  # noqa: E402
from odp_core import debconvert  # noqa: E402

HAS_DPKG = shutil.which("dpkg-deb") is not None


def build_deb(tmp: pathlib.Path, *, name="tlauncher", version="1.0",
              arch="amd64", depends="default-jre, libgtk-3-0",
              extra_files=None, maintainer="postinst") -> pathlib.Path:
    pkg = tmp / "pkg"
    (pkg / "DEBIAN").mkdir(parents=True, exist_ok=True)
    (pkg / "DEBIAN" / "control").write_text(
        f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
        f"Maintainer: x <x@example.com>\nDepends: {depends}\nDescription: fixture\n",
        encoding="utf-8")
    binp = pkg / "usr" / "bin"
    binp.mkdir(parents=True, exist_ok=True)
    launcher = binp / name
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)
    for rel, content in (extra_files or {}).items():
        target = pkg / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if maintainer:
        script = pkg / "DEBIAN" / maintainer
        script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        script.chmod(0o755)
    out = tmp / f"{name}_{version}_{arch}.deb"
    subprocess.run(["dpkg-deb", "--build", str(pkg), str(out)],
                   check=True, capture_output=True)
    return out


class SniffTests(unittest.TestCase):
    def test_rejects_non_deb_bytes(self):
        for bad in (b"PK\x03\x04zipfile", b"#!/bin/sh\n", b"", b"<html>"):
            with self.subTest(bad=bad[:8]), self.assertRaises(debconvert.ConversionError):
                debconvert.sniff_package(bad)

    def test_accepts_ar_magic(self):
        self.assertEqual(debconvert.sniff_package(b"!<arch>\n" + b"x" * 20), "deb")


class DependencyReportTests(unittest.TestCase):
    def test_known_hints_and_unresolved_are_separated(self):
        report = debconvert.analyse_dependencies(
            ["default-jre", "libgtk-3-0", "weird-package (>= 2)", "tlauncher"], "tlauncher")
        self.assertEqual(report.hints["default-jre"], "jre-openjdk")
        self.assertEqual(report.hints["libgtk-3-0"], "gtk3")
        self.assertIn("weird-package", report.unresolved)
        self.assertIn("tlauncher", report.ignored_internal)

    def test_alternatives_use_the_first_known_option(self):
        report = debconvert.analyse_dependencies(["default-jre | java11-runtime"], "x")
        self.assertEqual(report.hints["default-jre | java11-runtime"], "jre-openjdk")


@unittest.skipUnless(HAS_DPKG, "dpkg-deb required to build fixtures")
class ConvertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.deb = build_deb(self.root, extra_files={
            "usr/share/applications/tlauncher.desktop": "[Desktop Entry]\nName=T\n"})

    def tearDown(self):
        self.tmp.cleanup()

    def convert(self, mode="payload", **kw):
        return debconvert.build_arch_package(
            self.deb, self.root / "out", mode=mode, deb_analyze=analyze_deb.analyze, **kw)

    def test_conversion_produces_an_installable_archive(self):
        result = self.convert()
        output = pathlib.Path(result.output)
        self.assertTrue(output.name.endswith(".pkg.tar.gz"))
        self.assertEqual(result.arch, "x86_64")
        with tarfile.open(output) as tar:
            names = tar.getnames()
            self.assertIn(".PKGINFO", names)
            self.assertIn("usr/bin/tlauncher", names)
            pkginfo = tar.extractfile(".PKGINFO").read().decode()
        self.assertIn("pkgname = tlauncher", pkginfo)
        self.assertIn("pkgver = 1.0-1", pkginfo)
        # Newer makepkg files use the `.PKGINFO` name; a dot-prefixed file must
        # be the FIRST entry so pacman can read metadata cheaply.
        self.assertEqual(names[0], ".PKGINFO")

    def test_no_debian_maintainer_script_is_copied(self):
        result = self.convert()
        with tarfile.open(result.output) as tar:
            names = tar.getnames()
        self.assertNotIn("DEBIAN/postinst", names)
        self.assertFalse(any(n.endswith("postinst") for n in names))

    def test_dependencies_are_not_invented_as_arch_depends(self):
        result = self.convert()
        with tarfile.open(result.output) as tar:
            pkginfo = tar.extractfile(".PKGINFO").read().decode()
        # No real `depend =` lines; hints are comments only.
        self.assertNotIn("\ndepend = ", pkginfo)
        self.assertIn("dependency-hint:", pkginfo)

    def test_wrapper_mode_copies_no_payload_and_writes_launcher(self):
        """The DistroBridge route is parked, not cancelled: keep it working.

        If it broke silently, picking DistroBridge up again would start from a
        broken feature instead of a working one.
        """
        result = self.convert(mode="wrapper")
        self.assertEqual(result.mode, "wrapper")
        self.assertEqual(result.files, 1)
        with tarfile.open(result.output) as tar:
            names = tar.getnames()
            script = tar.extractfile("usr/bin/tlauncher").read().decode()
            mode = tar.getmember("usr/bin/tlauncher").mode
        self.assertIn("distrobridge install", script)
        self.assertEqual(mode & 0o777, 0o755)
        self.assertNotIn("usr/share/applications/tlauncher.desktop", names)

    def test_unsafe_name_override_is_rejected(self):
        with self.assertRaises(debconvert.ConversionError):
            self.convert(package_name="../../etc/passwd")

    def test_existing_output_is_not_overwritten(self):
        self.convert()
        with self.assertRaises(debconvert.ConversionError):
            self.convert()

    def test_same_input_produces_identical_bytes(self):
        first = pathlib.Path(self.convert().output).read_bytes()
        (self.root / "out").rename(self.root / "out1")
        second = pathlib.Path(self.convert().output).read_bytes()
        self.assertEqual(first, second, "conversion should be reproducible")

    def test_receipt_is_recorded_without_raw_paths(self):
        result = self.convert()
        db = self.root / "receipts.sqlite3"
        debconvert.record_receipt(db, result, actor="tester")
        import sqlite3
        with sqlite3.connect(db) as conn:
            rows = conn.execute("SELECT actor,sha256,mode FROM conversion_receipts").fetchall()
        self.assertEqual(rows, [("tester", result.sha256, "payload")])


@unittest.skipUnless(HAS_DPKG, "dpkg-deb required to build fixtures")
class ConverterWebTests(unittest.TestCase):
    def setUp(self):
        from odp_core.converter_web import ConverterState, create_converter_handler
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.deb = build_deb(self.root)
        self.state = ConverterState(
            token="unit-test-token-123456", out_dir=self.root / "out",
            receipts_db=self.root / "r.sqlite3", public_origin=None)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          create_converter_handler(self.state))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def get(self, path, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return urlopen(Request(self.base + path, headers=headers), timeout=10)

    def upload(self, data, token="unit-test-token-123456", mode=""):
        boundary = "----odpboundary"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"package\"; "
                f"filename=\"t.deb\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
        body += data + f"\r\n--{boundary}--\r\n".encode()
        request = Request(f"{self.base}/api/convert{mode}", data=body, method="POST",
                          headers={"Authorization": f"Bearer {token}",
                                   "Content-Type": f"multipart/form-data; boundary={boundary}"})
        return urlopen(request, timeout=30)

    def test_download_link_works_without_an_authorization_header(self):
        """A browser cannot send a bearer token when you click a link.

        The response must therefore carry a signed, expiring ticket that the
        link itself uses. Without one, the download stays refused.
        """
        response = self.upload(self.deb.read_bytes())
        data = json.loads(response.read())
        self.assertIn("t=", data["download"])

        # Exactly what clicking the link does: a plain GET, no headers.
        with urlopen(self.base + data["download"], timeout=10) as dl:
            body = dl.read()
        self.assertEqual(hashlib.sha256(body).hexdigest(), data["sha256"])

        # No ticket, no token: still refused.
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/download/" + data["filename"], timeout=10)
        self.assertEqual(caught.exception.code, 401)

    def test_a_ticket_is_bound_to_one_file_and_expires(self):
        response = self.upload(self.deb.read_bytes())
        data = json.loads(response.read())
        ticket = data["download"].split("t=", 1)[1]

        # The same ticket must not unlock a different file.
        self.assertFalse(self.state.download_token_ok("other.pkg.tar.gz", ticket))
        self.assertTrue(self.state.download_token_ok(data["filename"], ticket))

        # A forged or stale ticket must not unlock anything.
        self.assertFalse(self.state.download_token_ok(data["filename"], "1.deadbeef"))
        self.assertFalse(self.state.download_token_ok(
            data["filename"], ticket, max_age=-1))

    def test_response_does_not_reveal_server_temp_paths(self):
        response = self.upload(self.deb.read_bytes())
        report = json.loads(response.read())["report"]
        self.assertNotIn("odp-convert-", json.dumps(report))
        self.assertEqual(report["source"], "t.deb")

    def test_health_is_public(self):
        self.assertEqual(json.loads(self.get("/health").read())["status"], "ok")

    def test_page_requires_token(self):
        with self.assertRaises(HTTPError) as ctx:
            self.get("/")
        self.assertEqual(ctx.exception.code, 401)
        body = self.get("/", token="unit-test-token-123456").read().decode()
        self.assertIn("Debian", body)
        self.assertIn("foreign", body)  # the honest warning is on the page

    def test_upload_converts_and_downloads(self):
        data = self.deb.read_bytes()
        response = json.loads(self.upload(data).read())
        self.assertTrue(response["filename"].endswith(".pkg.tar.gz"))
        download = self.get(response["download"], token="unit-test-token-123456").read()
        import io
        with tarfile.open(fileobj=io.BytesIO(download)) as tar:
            self.assertIn(".PKGINFO", tar.getnames())

    def test_upload_without_token_is_rejected(self):
        with self.assertRaises(HTTPError) as ctx:
            self.upload(self.deb.read_bytes(), token="wrong-token-000000")
        self.assertEqual(ctx.exception.code, 401)

    def test_upload_of_non_deb_is_rejected_before_parsing(self):
        with self.assertRaises(HTTPError) as ctx:
            self.upload(b"PK\x03\x04not a deb")
        self.assertEqual(ctx.exception.code, 422)
        self.assertIn("not a Debian package", ctx.exception.read().decode())

    def test_download_rejects_path_traversal(self):
        with self.assertRaises(HTTPError) as ctx:
            self.get("/api/download/..%2f..%2fetc%2fpasswd", token="unit-test-token-123456")
        self.assertEqual(ctx.exception.code, 404)

    def test_origin_guard_denies_foreign_origin(self):
        self.assertFalse(self.state.origin_ok("https://evil.example", f"127.0.0.1:{self.port}"))
        self.assertTrue(self.state.origin_ok(f"http://127.0.0.1:{self.port}",
                                             f"127.0.0.1:{self.port}"))

    def test_configured_public_origin_is_enforced(self):
        from odp_core.converter_web import ConverterState
        state = ConverterState(token="x" * 20, out_dir=self.root / "o",
                               receipts_db=self.root / "r2.sqlite3",
                               public_origin="https://convert.example")
        self.assertTrue(state.origin_ok("https://convert.example", "host"))
        self.assertFalse(state.origin_ok("https://other.example", "host"))

    def test_short_token_is_refused(self):
        from odp_core.converter_web import ConverterState
        with self.assertRaises(ValueError):
            ConverterState(token="short", out_dir=self.root / "o",
                           receipts_db=self.root / "r3.sqlite3")

    def test_server_refuses_to_start_without_opt_in(self):
        import os
        from unittest import mock
        from odp_core.converter_web import serve_converter
        with mock.patch.dict(os.environ, {"ODP_CONVERTER_ENABLED": "0"}, clear=False):
            with self.assertRaises(RuntimeError):
                serve_converter(out_dir=self.root / "o", receipts_db=self.root / "r.sqlite3")

    def test_non_local_bind_still_requires_an_explicit_token(self):
        import os
        from unittest import mock
        from odp_core.converter_web import serve_converter
        env = {"ODP_CONVERTER_ENABLED": "1", "ODP_CONVERTER_TOKEN": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            with self.assertRaisesRegex(RuntimeError, "non-local address"):
                serve_converter(host="0.0.0.0", out_dir=self.root / "o",
                                receipts_db=self.root / "r.sqlite3")

    def test_loopback_without_token_generates_one_and_serves(self):
        import os
        from unittest import mock
        from odp_core.converter_web import serve_converter
        env = {"ODP_CONVERTER_ENABLED": "1", "ODP_CONVERTER_TOKEN": ""}
        captured = {}

        class FakeServer:
            def __init__(self, address, handler):
                captured["address"] = address
                captured["handler"] = handler

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch("odp_core.converter_web.ThreadingHTTPServer", FakeServer), \
                mock.patch("builtins.print") as printed:
            code = serve_converter(host="127.0.0.1", port=8099,
                                   out_dir=self.root / "o",
                                   receipts_db=self.root / "r.sqlite3")
        self.assertEqual(code, 0)
        password_lines = [c for c in printed.call_args_list
                          if c.args and "password" in str(c.args[0])]
        self.assertTrue(password_lines, "the generated password must be printed")
        self.assertIn("generated", str(password_lines[0].args[0]))
        self.assertEqual(captured["address"][0], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()

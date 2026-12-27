"""Tests for the predetermined health checks: ordering, status honesty, JSON shape.

Hardware-shaped inputs are injected or faked (scan results, server
fetcher, Jarvis roots in temp dirs). The checks exercised for real are
the ones safe on any machine: interpreter version, worker imports,
loopback bind, and a ring round-trip inside a temporary directory.
"""

from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ultron_workers import health_check as hc
from ultron_workers.model_discovery import LocalModel, ScanResult

EXPECTED = [
    "python_version", "worker_imports", "loopback_bind", "ring_roundtrip",
    "disk_scan", "gguf_headers", "local_servers", "audio_devices",
    "camera", "gpu", "display_session", "jarvis_tree",
]


def _gguf_bytes(context: int = 8192) -> bytes:
    def s(text: str) -> bytes:
        raw = text.encode()
        return struct.pack("<Q", len(raw)) + raw

    kv = s("general.name") + struct.pack("<I", 8) + s("health-model")
    kv += s("llama.context_length") + struct.pack("<I", 10) + struct.pack("<Q", context)
    return b"GGUF" + struct.pack("<IQQ", 3, 0, 2) + kv + b"\x00" * 32


def _fake_scan(models):
    def scan(home=None):
        return ScanResult(models=list(models))

    return scan


def _by_name(results):
    return {r.name: r for r in results}


class RunOneTests(unittest.TestCase):
    def test_exception_becomes_fail_never_raises(self):
        def boom(ctx):
            raise RuntimeError("kaput")

        result = hc._run_one("boom", boom, {})
        self.assertEqual(result.status, hc.Status.FAIL)
        self.assertIn("kaput", result.detail)

    def test_status_and_detail_pass_through(self):
        result = hc._run_one("ok", lambda ctx: hc._skip("no device"), {})
        self.assertEqual(result.status, hc.Status.SKIP)
        self.assertEqual(result.detail, "no device")
        self.assertGreaterEqual(result.duration_ms, 0)


class RegistryTests(unittest.TestCase):
    def test_registry_fixed_order_and_unique(self):
        self.assertEqual([n for n, _ in hc.CHECKS], EXPECTED)

    def test_run_checks_order_and_machine_safe_checks_pass(self):
        results = hc.run_checks(scan_fn=_fake_scan([]), fetcher=lambda url: None)
        self.assertEqual([r.name for r in results], EXPECTED)
        by_name = _by_name(results)
        for name in ("python_version", "worker_imports", "loopback_bind", "ring_roundtrip", "disk_scan"):
            self.assertEqual(by_name[name].status, hc.Status.PASS, by_name[name].detail)
        self.assertEqual(by_name["gguf_headers"].status, hc.Status.SKIP)
        self.assertEqual(by_name["local_servers"].status, hc.Status.SKIP)
        self.assertEqual(by_name["jarvis_tree"].status, hc.Status.SKIP)


class GgufCheckTests(unittest.TestCase):
    def test_gguf_with_context_parses(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "m.gguf"
            path.write_bytes(_gguf_bytes())
            model = LocalModel(name="m", provider_id="x", source="gguf", location=str(path))
            results = hc.run_checks(scan_fn=_fake_scan([model]), fetcher=lambda url: None)
            gguf = _by_name(results)["gguf_headers"]
            self.assertEqual(gguf.status, hc.Status.PASS, gguf.detail)
            self.assertIn("ctx=8192", gguf.detail)

    def test_unreadable_gguf_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.gguf"
            path.write_bytes(b"not a gguf at all........")
            model = LocalModel(name="bad", provider_id="x", source="gguf", location=str(path))
            results = hc.run_checks(scan_fn=_fake_scan([model]), fetcher=lambda url: None)
            gguf = _by_name(results)["gguf_headers"]
            self.assertEqual(gguf.status, hc.Status.FAIL, gguf.detail)


class LocalServerCheckTests(unittest.TestCase):
    def test_injected_fetcher_reports_models(self):
        def fetcher(url):
            return {"models": [{"name": "phi3:mini", "size": 1}]} if "11434" in url else None

        results = hc.run_checks(scan_fn=_fake_scan([]), fetcher=fetcher)
        srv = _by_name(results)["local_servers"]
        self.assertEqual(srv.status, hc.Status.PASS, srv.detail)
        self.assertIn("phi3:mini", srv.detail)


class JarvisTreeTests(unittest.TestCase):
    def setUp(self):
        # A fake Jarvis root must not be masked by a real `core` package
        # already imported in this process: namespace packages merge every
        # sys.path portion, which would find the real modules and hide the
        # fake ones. Purge before and after each scenario.
        self._purge_core()
        self.addCleanup(self._purge_core)

    @staticmethod
    def _purge_core():
        for name in [n for n in sys.modules if n == "core" or n.startswith("core.")]:
            sys.modules.pop(name, None)

    @staticmethod
    def _root_with(td: str, local_detector_body: str) -> Path:
        root = Path(td)
        (root / "core").mkdir()
        # Regular package (like Jarvis's own core/): a bare namespace portion
        # would lose to the real core/ further down sys.path, regular wins.
        (root / "core" / "__init__.py").write_text("", encoding="utf-8")
        (root / "core" / "local_detector.py").write_text(local_detector_body, encoding="utf-8")
        return root

    def test_missing_dependency_skips(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._root_with(td, "import definitely_missing_dep_xyz_123\n")
            status, detail = hc._check_jarvis_tree({"root": root})
            self.assertEqual(status, hc.Status.SKIP, detail)
            self.assertIn("definitely_missing_dep_xyz_123", detail)

    def test_broken_core_module_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._root_with(td, "raise RuntimeError('boom')\n")
            status, detail = hc._check_jarvis_tree({"root": root})
            self.assertEqual(status, hc.Status.FAIL, detail)
            self.assertIn("boom", detail)


class OutputTests(unittest.TestCase):
    def test_summary_exit_code(self):
        ok = hc.CheckResult("a", hc.Status.PASS)
        skip = hc.CheckResult("b", hc.Status.SKIP)
        bad = hc.CheckResult("c", hc.Status.FAIL)
        self.assertEqual(hc.summary([ok, skip])["exit_code"], 0)
        self.assertEqual(hc.summary([ok, bad])["exit_code"], 1)

    def test_json_shape(self):
        doc = hc.to_jsonable([hc.CheckResult("a", hc.Status.PASS, "fine", 3)])
        self.assertEqual(
            doc["checks"][0],
            {"name": "a", "status": "pass", "detail": "fine", "duration_ms": 3},
        )
        self.assertEqual(doc["summary"]["pass"], 1)

    def test_main_exit_codes_with_stubbed_checks(self):
        failing = [hc.CheckResult("x", hc.Status.FAIL, "nope", 1)]
        passing = [hc.CheckResult("x", hc.Status.SKIP, "n/a", 1)]
        with mock.patch("ultron_workers.health_check.run_checks", return_value=failing):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = hc.main(["--json"])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(out.getvalue())["summary"]["fail"], 1)
        with mock.patch("ultron_workers.health_check.run_checks", return_value=passing):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = hc.main([])
            self.assertEqual(rc, 0)
            self.assertIn("[SKIP] x", out.getvalue())


if __name__ == "__main__":
    unittest.main()

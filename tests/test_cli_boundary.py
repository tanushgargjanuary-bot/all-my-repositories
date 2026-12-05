"""CLI boundary tests: configuration wiring, exit codes and structured errors."""

import contextlib
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from odp_core.cli import main


class CliConfigurationTests(unittest.TestCase):
    def test_invalid_environment_is_a_clean_exit_not_a_traceback(self):
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, {"ODP_ENV": "prod-ish"}):
            with contextlib.redirect_stderr(stderr):
                code = main(["health", "--db", "x=/tmp/does-not-exist.sqlite3"])
        self.assertEqual(code, 2)
        self.assertIn("ODP_ENV", stderr.getvalue())

    def test_expected_operational_failure_returns_exit_two_with_message(self):
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stderr(stderr):
                code = main(["verify-backup", str(pathlib.Path(tmp) / "missing")])
        self.assertEqual(code, 2)
        self.assertIn("odp:", stderr.getvalue())

    def test_help_exits_cleanly(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            main(["--help"])
        self.assertEqual(ctx.exception.code, 0)


class ServerAuthWiringTests(unittest.TestCase):
    def test_serve_portfolio_requires_non_empty_token_when_set(self):
        from odp_core.server import serve_portfolio
        with self.assertRaises(ValueError):
            serve_portfolio(registry_db=":memory:", auth_token="   ")

    def test_create_handler_enforces_bearer_when_token_given(self):
        import threading
        from http.server import ThreadingHTTPServer
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "registry.sqlite3"
            from odp_core.provider_registry import ProviderRegistry
            ProviderRegistry(db)  # create schema, no rows
            server = ThreadingHTTPServer(("127.0.0.1", 0),
                                         __import__("odp_core.server", fromlist=["create_handler"])
                                         .create_handler(db, auth_token="s3cret"))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                # /health stays open for liveness probes.
                with urlopen(f"http://127.0.0.1:{port}/health") as resp:
                    self.assertEqual(resp.status, 200)
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(f"http://127.0.0.1:{port}/api/summary")
                self.assertEqual(ctx.exception.code, 401)
                request = Request(f"http://127.0.0.1:{port}/api/summary",
                                  headers={"Authorization": "Bearer s3cret"})
                with urlopen(request) as resp:
                    self.assertEqual(json.loads(resp.read())["total_resources"], 0)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()

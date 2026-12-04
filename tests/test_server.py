import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry
from odp_core.server import create_handler


class PortfolioServerTests(unittest.TestCase):
    def test_read_only_endpoints_return_summary_repos_and_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "registry.sqlite3"
            obs = ResourceObservation(
                provider="github",
                provider_resource_id="42",
                resource_type="repository",
                display_name="owner/demo",
                classification="internal",
                source_uri="https://github.com/owner/demo",
                canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc),
                metadata={"full_name": "owner/demo"},
            )
            ProviderRegistry(db).record_batch((obs,))

            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(db))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{port}/health") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read())["status"], "ok")

                with urlopen(f"http://127.0.0.1:{port}/api/summary") as resp:
                    summary = json.loads(resp.read())
                    self.assertEqual(summary["total_resources"], 1)

                with urlopen(f"http://127.0.0.1:{port}/api/repos?query=demo") as resp:
                    repos = json.loads(resp.read())
                    self.assertEqual(repos["count"], 1)
                    self.assertEqual(repos["repositories"][0]["display_name"], "owner/demo")

                with urlopen(f"http://127.0.0.1:{port}/") as resp:
                    html_body = resp.read().decode("utf-8")
                    self.assertIn("ODP Repository Portfolio", html_body)
                    self.assertIn("owner/demo", html_body)
            finally:
                server.shutdown()
                server.server_close()

    def test_bearer_auth_protects_endpoints_when_configured(self):
        from urllib.error import HTTPError
        from urllib.request import Request

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "registry.sqlite3"
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(db, auth_token="secret-123"))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{port}/health") as resp:
                    self.assertEqual(resp.status, 200)

                with self.assertRaises(HTTPError) as ctx:
                    urlopen(f"http://127.0.0.1:{port}/api/summary")
                self.assertEqual(ctx.exception.code, 401)

                req = Request(
                    f"http://127.0.0.1:{port}/api/summary",
                    headers={"Authorization": "Bearer secret-123"},
                )
                with urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
            finally:
                server.shutdown()
                server.server_close()

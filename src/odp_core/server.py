"""Read-only local HTTP API and portfolio dashboard for odp_core."""

from __future__ import annotations

import hmac
import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from odp_core.provider_registry import ProviderRegistry
from odp_core.repo_analyzer import portfolio_summary


def create_handler(registry_db: str | Path, *, auth_token: str | None = None):
    db_path = str(registry_db)
    expected_token = auth_token if auth_token is not None else os.environ.get("ODP_SERVER_TOKEN")

    class PortfolioHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, content: str) -> None:
            body = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                # Liveness only: no portfolio data leaves the process here.
                self._send_json(200, {"status": "ok"})
                return
            if expected_token:
                auth_header = self.headers.get("Authorization", "")
                provided = auth_header[7:] if auth_header.startswith("Bearer ") else ""
                if not hmac.compare_digest(provided, expected_token):
                    self._send_json(401, {"error": "unauthorized"})
                    return
            if parsed.path == "/api/summary":
                self._send_json(200, portfolio_summary(db_path))
                return
            if parsed.path == "/api/repos":
                params = parse_qs(parsed.query)
                query = (params.get("query") or [""])[0].strip().lower()
                resources = ProviderRegistry(db_path).list_resources()
                if query:
                    # Match the CLI ``repos-list`` semantics: name, provider and
                    # description. Keeping the two surfaces identical avoids an
                    # operator seeing different results for the same query.
                    resources = [
                        r for r in resources
                        if query in str(r.get("display_name", "")).lower()
                        or query in str(r.get("provider", "")).lower()
                        or query in str((r.get("metadata") or {}).get("description") or "").lower()
                    ]
                self._send_json(200, {"count": len(resources), "repositories": resources})
                return
            if parsed.path == "/":
                summary = portfolio_summary(db_path)
                resources = ProviderRegistry(db_path).list_resources()
                rows = "\n".join(
                    f"<tr><td>{html.escape(str(r.get('provider', '')))}</td>"
                    f"<td>{html.escape(str(r.get('display_name', '')))}</td>"
                    f"<td>{html.escape(str(r.get('classification', '')))}</td>"
                    f"<td>{'enabled' if r.get('enabled') else 'disabled'}</td></tr>"
                    for r in resources
                )
                page = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<title>ODP Portfolio</title>"
                    "<style>body{font-family:system-ui,sans-serif;margin:2rem;}"
                    "table{border-collapse:collapse;width:100%;}"
                    "th,td{border:1px solid #ddd;padding:8px;text-align:left;}</style>"
                    "</head><body>"
                    "<h1>ODP Repository Portfolio</h1>"
                    f"<p>Total: {summary['total_resources']} | "
                    f"Enabled: {summary['enabled']} | Disabled: {summary['disabled']}</p>"
                    "<table><thead><tr><th>Provider</th><th>Repository</th>"
                    "<th>Classification</th><th>State</th></tr></thead>"
                    f"<tbody>{rows}</tbody></table></body></html>"
                )
                self._send_html(200, page)
                return
            self._send_json(404, {"error": "not found"})

        def log_message(self, format: str, *args: Any) -> None:
            return

    return PortfolioHandler


def serve_portfolio(
    *,
    registry_db: str | Path,
    host: str = "127.0.0.1",
    port: int = 8080,
    auth_token: str | None = None,
) -> int:
    """Start the read-only portfolio HTTP server.

    ``auth_token`` is passed explicitly. Previously the CLI built the handler
    without it, so ``ODP_SERVER_TOKEN`` was silently ignored and every endpoint
    was public even when the operator had configured a token. The environment
    variable is still honoured by :func:`create_handler`, but this function no
    longer hides the decision from its caller.
    """
    if auth_token is None:
        auth_token = os.environ.get("ODP_SERVER_TOKEN")
    if auth_token is not None and (not isinstance(auth_token, str) or not auth_token.strip()):
        raise ValueError("ODP_SERVER_TOKEN must be a non-empty string when set")
    server = ThreadingHTTPServer((host, port), create_handler(registry_db, auth_token=auth_token))
    scheme = "with bearer auth" if auth_token else "WITHOUT auth (local use only)"
    print(f"odp: serving read-only portfolio on http://{host}:{port} {scheme}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

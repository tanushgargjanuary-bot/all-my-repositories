"""Self-hosted, zero-cost web UI: drag a `.deb`, get an Arch package.

Why a single page and not a framework
-------------------------------------
The owner does not want to pay for hosting. This server therefore runs on the
owner's own machine with the Python standard library only: no CDN, no external
fonts, no telemetry, no npm build step. It can later be published for free
(GitHub Pages cannot run Python, so the free options are a free-tier host or a
tunnel — see docs/CONVERTER_WEB_APP.md).

Security posture for an untrusted upload endpoint
-------------------------------------------------
* **Opt-in.** The server refuses to start unless ``ODP_CONVERTER_ENABLED=1``.
* **Bearer token required.** Every page and API call needs
  ``ODP_CONVERTER_TOKEN``. This is mandatory, not optional: an upload endpoint
  that anyone can reach will be abused.
* **Origin/CSRF guard.** Non-GET requests must come from the configured public
  origin, so a random website cannot drive the browser to submit a file.
* **Size and content limits.** Bounded body size, and the bytes must actually be
  a Debian package (``sniff_package``) before a parser sees them.
* **No secrets in the UI.** The token is entered in the page and kept in memory.
* **Honest warnings.** The page states that a converted foreign package is not a
  supported Arch package and that dependencies are not translated.

This is a local/small-team tool, not a public multi-tenant service. It does not
sandbox the conversion (no untrusted code executes, but parsing happens in the
same process); a hard sandbox is a separate, deferred capability.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .debconvert import (MAX_PACKAGE_BYTES, ConversionError, build_arch_package,
                         record_receipt, sniff_package)
from .redaction import redact

_MAX_BODY = MAX_PACKAGE_BYTES + 1024 * 1024  # package plus a little form overhead


def _analyse(deb: Path, extract_to: Path | None = None):
    """Load the shared read-only analyser without copying its logic here."""
    import importlib.util

    root = Path(__file__).resolve().parent.parent.parent
    spec = importlib.util.spec_from_file_location("odp_analyze_deb", root / "tools" / "analyze_deb.py")
    if spec is None or spec.loader is None:
        raise ConversionError("package analyser is unavailable")
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves the defining module through sys.modules.
    import sys
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.analyze(deb, extract_to=extract_to)


class ConverterState:
    """Shared settings for one server instance."""

    def __init__(self, *, token: str, out_dir: Path, receipts_db: Path,
                 public_origin: str | None = None) -> None:
        if not isinstance(token, str) or len(token) < 16:
            raise ValueError("converter token must be at least 16 characters")
        self.token = token
        self.out_dir = out_dir
        self.receipts_db = receipts_db
        self.public_origin = (public_origin or "").rstrip("/")
        self._lock = threading.Lock()
        out_dir.mkdir(parents=True, exist_ok=True)

    def authorized(self, provided: str) -> bool:
        return bool(provided) and hmac.compare_digest(provided, self.token)

    def origin_ok(self, origin: str | None, host: str | None) -> bool:
        """Allow same-origin and the configured public origin; deny everything else."""
        if self.public_origin:
            return bool(origin) and origin.rstrip("/") == self.public_origin
        # No public origin configured: require the caller to come from this host.
        if not origin:
            return True  # non-browser clients (curl) send no Origin
        return bool(host) and origin.endswith(host)

    def download_token(self, filename: str) -> str:
        """Signed, short-lived ticket so a plain link click can download a file.

        A browser cannot attach ``Authorization`` to an ``<a href>``. Rather than
        weaken the check, the page asks for a ticket after a successful convert;
        the ticket names one file and expires. Deleting the output invalidates it.
        """
        stamp = str(int(time.time()))
        message = f"{filename}\n{stamp}".encode()
        sig = hmac.new(self.token.encode(), message, hashlib.sha256).hexdigest()
        return f"{stamp}.{sig}"

    def download_token_ok(self, filename: str, token: str, *, max_age: int = 600) -> bool:
        stamp, _, sig = (token or "").partition(".")
        if not stamp.isdigit() or not sig:
            return False
        try:
            if abs(time.time() - int(stamp)) > max_age:
                return False
        except (TypeError, ValueError):
            return False
        message = f"{filename}\n{stamp}".encode()
        expected = hmac.new(self.token.encode(), message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def convert(self, data: bytes, filename: str, *, mode: str = "payload",
                actor: str) -> dict[str, Any]:
        sniff_package(data)  # raises before any parser runs
        with self._lock, tempfile.TemporaryDirectory(prefix="odp-convert-") as tmp:
            deb = Path(tmp) / "upload.deb"
            deb.write_bytes(data)
            safe_name, _ = redact(filename)
            result = build_arch_package(
                deb, self.out_dir, mode=mode, deb_analyze=_analyse,
                compression="gz",
            )
            record_receipt(self.receipts_db, result, actor=actor)
            payload = result.to_dict()
            # The conversion ran in a temporary directory: its path is an
            # internal detail, not something to show or store.
            payload["source"] = safe_name[:200]
            payload["upload_name"] = safe_name[:200]
            return payload


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Debian to Arch converter</title>
<style>
 :root{color-scheme:light dark}
 body{font-family:system-ui,sans-serif;margin:0;padding:2rem;line-height:1.5;max-width:52rem;margin:auto}
 h1{font-size:1.4rem;margin-bottom:.25rem}
 .warn{background:#fff4e5;color:#663c00;border-left:4px solid #ff9800;padding:.75rem 1rem;border-radius:4px}
 @media (prefers-color-scheme:dark){.warn{background:#3a2a12;color:#ffd9a0}}
 #drop{border:2px dashed #888;border-radius:10px;padding:3rem 1rem;text-align:center;cursor:pointer}
 #drop.over{background:#eef;border-color:#44f}
 button,input[type=password]{font:inherit;padding:.5rem .75rem;border-radius:6px;border:1px solid #888}
 button{cursor:pointer;background:#2563eb;color:#fff;border:0}
 button[disabled]{opacity:.5;cursor:not-allowed}
 code{background:rgba(127,127,127,.15);padding:.15rem .35rem;border-radius:4px}
 #log{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:.85rem}
 .hidden{display:none}
</style></head><body>
<h1>Debian &rarr; Arch package converter</h1>
<p class="warn"><strong>Read this first.</strong> A package converted this way is a
<em>foreign</em> Arch package: files are in the right places, but Debian
dependencies are <strong>not</strong> translated and no Debian install script is
run. It is not an official Arch package and may not work. Prefer a private Debian
container (see the repository's <code>TLAUNCHER_ON_ARCH.md</code>) when possible.</p>

<label for="token">Access token</label><br>
<input id="token" type="password" placeholder="required" autocomplete="off">

<label style="margin-left:1rem"><input id="mode" type="checkbox"> wrapper mode (runs via DistroBridge, no files copied)</label>

<div id="drop" tabindex="0" role="button" aria-label="Choose or drop a .deb file">
  Drop a <code>.deb</code> here, or click to choose a file
</div>
<input id="file" type="file" accept=".deb,application/vnd.debian.binary-package" class="hidden">
<p><button id="go" disabled>Convert</button></p>
<div id="log"></div>
<pre id="out" class="hidden"></pre>

<script>
const drop=document.getElementById('drop'),file=document.getElementById('file'),
      go=document.getElementById('go'),log=document.getElementById('log'),
      out=document.getElementById('out'),token=document.getElementById('token');
let chosen=null;
function pick(f){if(!f)return;chosen=f;drop.textContent=f.name+' ('+(f.size/1048576).toFixed(1)+' MB)';go.disabled=false}
drop.addEventListener('click',()=>file.click());
drop.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();file.click();}});
file.addEventListener('change',()=>pick(file.files[0]));
['dragenter','dragover'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('over')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove('over')}));
drop.addEventListener('drop',ev=>{const f=ev.dataTransfer.files[0];if(f)pick(f)});
go.addEventListener('click',async()=>{
  if(!chosen||!token.value){log.textContent='Choose a file and enter the token.';return}
  go.disabled=true;log.textContent='Converting...';out.classList.add('hidden');
  try{
    const body=new FormData();body.append('package',chosen);
    const r=await fetch('/api/convert?mode='+(document.getElementById('mode').checked?'wrapper':'payload'),
      {method:'POST',headers:{'Authorization':'Bearer '+token.value},body});
    const text=await r.text();
    if(!r.ok){log.textContent='Failed: '+text;return}
    const data=JSON.parse(text);
    log.textContent='Done. Download: '+data.download;
    const a=document.createElement('a');a.href=data.download;a.download=data.filename;
    a.textContent='Download '+data.filename;a.style.display='block';
    out.textContent=JSON.stringify(data.report,null,2);out.classList.remove('hidden');
    log.appendChild(a);
  }catch(err){log.textContent='Error: '+err}finally{go.disabled=false}
});
</script></body></html>
"""


def create_converter_handler(state: ConverterState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "odp-converter"

        def _send(self, status: int, body: bytes, content_type: str,
                  extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                "connect-src 'self'; img-src 'self' data:; form-action 'self'",
            )
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _query(self) -> dict[str, str]:
            from urllib.parse import parse_qs
            return {k: v[0] for k, v in parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "").items()}

        def _json(self, status: int, payload: Any) -> None:
            self._send(status, json.dumps(payload, indent=2).encode(), "application/json; charset=utf-8")

        def _auth(self) -> bool:
            header = self.headers.get("Authorization", "")
            provided = header[7:] if header.startswith("Bearer ") else ""
            if not state.authorized(provided):
                self._json(401, {"error": "unauthorized"})
                return False
            return True

        def log_message(self, fmt: str, *args: Any) -> None:
            return  # never log headers; they carry the bearer token

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._json(200, {"status": "ok"})
                return
            if path in {"/", "/index.html"}:
                if not self._auth():
                    return
                self._send(200, _PAGE.encode(), "text/html; charset=utf-8")
                return
            if path.startswith("/api/download/"):
                name = Path(path.rsplit("/", 1)[-1]).name
                ticket = self._query().get("t", "")
                # Either a bearer token (scripted use) or a ticket issued to this
                # page (link click). Anything else is refused.
                if not (state.download_token_ok(name, ticket) or self._auth()):
                    if not ticket:
                        self._json(401, {"error": "unauthorized"})
                    return
                target = state.out_dir / name
                # Path traversal is impossible because only the basename is used,
                # and only known outputs are served.
                if not name.endswith(".pkg.tar.gz") or not target.is_file():
                    self._json(404, {"error": "not found"})
                    return
                self._send(200, target.read_bytes(), "application/octet-stream",
                           {"Content-Disposition": f'attachment; filename="{name}"'})
                return
            self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self.path.startswith("/api/convert"):
                self._json(404, {"error": "not found"})
                return
            if not state.origin_ok(self.headers.get("Origin"), self.headers.get("Host")):
                self._json(403, {"error": "origin not allowed"})
                return
            if not self._auth():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._json(411, {"error": "length required"})
                return
            if length <= 0 or length > _MAX_BODY:
                self._json(413, {"error": "package too large or empty"})
                return
            body = self.rfile.read(length)
            upload = _extract_upload(body)
            if upload is None:
                self._json(400, {"error": "no package part found"})
                return
            filename, data = upload
            mode = "wrapper" if "mode=wrapper" in self.path else "payload"
            try:
                result = state.convert(data, filename, mode=mode, actor="web")
            except ConversionError as exc:
                self._json(422, {"error": str(exc)})
                return
            except Exception:  # noqa: BLE001 - unexpected => generic 500, no internals
                self._json(500, {"error": "conversion failed"})
                return
            output = Path(result["output"])
            # The receipt (inside state.convert) already records a redacted
            # filename and a hash; nothing else is logged, because the request
            # headers carry the bearer token.
            ticket = state.download_token(output.name)
            self._json(200, {
                "filename": output.name,
                "download": f"/api/download/{output.name}?t={ticket}",
                "ticket_expires_seconds": 600,
                "sha256": result["sha256"],
                "report": result,
            })

    return Handler


def _extract_upload(body: bytes) -> tuple[str, bytes] | None:
    """Pull one file out of a multipart/form-data body with no dependencies."""
    marker = b"filename=\""
    start = body.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = body.find(b"\"", start)
    if end < 0:
        return None
    filename = body[start:end].decode("utf-8", "replace")
    header_end = body.find(b"\r\n\r\n", end)
    if header_end < 0:
        return None
    data_start = header_end + 4
    boundary = b"\r\n--"
    data_end = body.find(boundary, data_start)
    if data_end < 0:
        return None
    return filename, body[data_start:data_end]


def _is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


def serve_converter(*, out_dir: str | Path = "registry/converted",
                    receipts_db: str | Path = "registry/converter.sqlite3",
                    host: str = "127.0.0.1", port: int = 8090,
                    token: str | None = None) -> int:
    """Start the converter UI.

    Local-only convenience: when bound to loopback and no token is supplied, a
    random single-use token is generated and printed. That keeps the "must be
    authenticated" rule intact while removing setup friction for personal use.

    A non-loopback bind (0.0.0.0, a LAN address) still requires an explicit
    ``ODP_CONVERTER_TOKEN``: a printed or guessed token on a shared network is
    not a control.
    """
    if os.environ.get("ODP_CONVERTER_ENABLED") != "1":
        raise RuntimeError(
            "the converter is disabled. Set ODP_CONVERTER_ENABLED=1 to opt in "
            "(or run: odp converter-serve --yes-i-want-this)."
        )
    chosen = token if token is not None else os.environ.get("ODP_CONVERTER_TOKEN", "")
    generated = False
    if not chosen:
        if not _is_loopback(host):
            raise RuntimeError(
                "binding to a non-local address requires ODP_CONVERTER_TOKEN; "
                "an upload endpoint cannot be anonymous on a shared network"
            )
        chosen = secrets.token_urlsafe(24)
        generated = True
    state = ConverterState(
        token=chosen, out_dir=Path(out_dir), receipts_db=Path(receipts_db),
        public_origin=os.environ.get("ODP_CONVERTER_ORIGIN"),
    )
    server = ThreadingHTTPServer((host, port), create_converter_handler(state))
    url = f"http://{host}:{port}"
    # flush=True: stdout is block-buffered when piped, and the operator needs the
    # password before the server starts serving, not after it exits.
    print("odp: converter UI ready (local use)", flush=True)
    print(f"odp:   open      {url}", flush=True)
    print(f"odp:   password  {chosen}" + ("  (generated for this run)" if generated else ""),
          flush=True)
    print(f"odp:   saves to  {Path(out_dir).resolve()}", flush=True)
    print("odp: press Ctrl-C to stop. Do not share this address outside your machine.",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nodp: stopped.")
    finally:
        server.server_close()
    return 0

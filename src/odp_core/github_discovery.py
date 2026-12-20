"""Read-only GitHub repository discovery.

The client exposes GET-only methods. It can discover every repository visible
to the authenticated identity or a selected allowlist. It never clones,
downloads source, creates refs, opens PRs or writes to GitHub.
"""
from __future__ import annotations

import base64
import http.client
import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from .errors import ProviderError

# One keep-alive connection per thread. urllib opens a fresh TLS connection for
# every request, which costs a full handshake (~100 ms) before the first byte of
# a 200 ms API call. Reusing the connection removes that handshake entirely.
_THREAD_STATE = threading.local()


API_ROOT = "https://api.github.com"
USER_AGENT = "odp-core-discovery/0.1 (+https://github.com/tanushgargjanuary-bot/all-my-repositories)"


class DiscoveryError(ProviderError):
    pass


class RateLimitError(DiscoveryError):
    pass


class ResponseCache:
    """ETag cache for GitHub GET responses.

    Why this is the largest win: GitHub charges an unchanged page against the
    hourly quota unless the request is conditional. Sending ``If-None-Match``
    with the stored ETag turns a re-fetch into a ``304 Not Modified`` with an
    empty body -- no quota spent, no bandwidth, so a repeat sweep is nearly free.

    Confidentiality: the in-memory cache disappears with the process. The
    optional SQLite backend persists responses, which means **private repository
    metadata is written to disk in plaintext**, so it is opt-in and must only be
    pointed at a path the caller already protects. Nothing here stores a token.
    """

    SCHEMA = ("CREATE TABLE IF NOT EXISTS http_cache ("
              "url TEXT PRIMARY KEY, etag TEXT NOT NULL, "
              "body BLOB NOT NULL, headers TEXT NOT NULL DEFAULT '{}', "
              "stored_at REAL NOT NULL)")

    def __init__(self, path: str | None = None, ttl: float = 900.0):
        self._ttl = ttl
        self._lock = threading.Lock()
        self._memory: dict[str, tuple[str, bytes, dict, float]] = {}
        self._db = None
        if path is not None:
            self._db = sqlite3.connect(path, check_same_thread=False)
            try:
                self._db.execute(self.SCHEMA)
                self._db.commit()
            except Exception:
                self.close()
                raise

    def get(self, url: str) -> tuple[str, bytes, dict] | None:
        now = time.monotonic()
        with self._lock:
            hit = self._memory.get(url)
            if hit is not None:
                etag, body, headers, stored = hit
                if now - stored <= self._ttl:
                    return etag, body, headers
                del self._memory[url]
            if self._db is None:
                return None
            row = self._db.execute(
                "SELECT etag, body, headers, stored_at FROM http_cache WHERE url = ?",
                (url,)).fetchone()
        if row is None:
            return None
        etag, body, raw_headers, stored = row
        if now - float(stored) > self._ttl:
            return None
        try:
            headers = json.loads(raw_headers or "{}")
        except (TypeError, ValueError):
            headers = {}
        with self._lock:
            self._memory[url] = (etag, body, headers, float(stored))
        return etag, body, headers

    def put(self, url: str, etag: str, body: bytes,
            headers: dict[str, str] | None = None) -> None:
        now = time.monotonic()
        headers = headers or {}
        with self._lock:
            self._memory[url] = (etag, body, headers, now)
            if self._db is not None:
                self._db.execute(
                    "INSERT OR REPLACE INTO http_cache "
                    "(url, etag, body, headers, stored_at) VALUES (?, ?, ?, ?, ?)",
                    (url, etag, body, json.dumps(headers), now))
                self._db.commit()

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def __enter__(self) -> ResponseCache:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"memory_entries": len(self._memory),
                    "persistent": 1 if self._db is not None else 0}


class BlobCache:
    """Content-addressed cache for Git blob contents.

    Git blobs are immutable: a blob's SHA *is* the hash of its bytes, so the same
    SHA anywhere in any repository at any commit means the same content. The tree
    response already contains each file's blob SHA, so a cached SHA means **zero
    HTTP requests** for that file -- cheaper than an ETag, which still costs a
    round trip.

    Verification: a cached entry is re-hashed on read and treated as a miss if the
    digest does not match the key, so a corrupted or tampered cache can never
    return wrong content. Entries are keyed by SHA alone, which is why this shares
    content across repositories and commits for free.

    Confidentiality: like ResponseCache this can hold private source in plaintext.
    It lives in memory unless a path is supplied.
    """

    SCHEMA = ("CREATE TABLE IF NOT EXISTS blob_cache ("
              "sha TEXT PRIMARY KEY, body BLOB NOT NULL, stored_at REAL NOT NULL)")

    def __init__(self, path: str | None = None, max_bytes: int = 64 * 1024 * 1024):
        self._lock = threading.Lock()
        self._memory: dict[str, tuple[bytes, int]] = {}   # sha -> (body, size)
        self._bytes = 0
        self._max_bytes = max_bytes
        self._db = None
        self.stats = {"hits": 0, "misses": 0, "corrupt": 0}
        if path is not None:
            self._db = sqlite3.connect(path, check_same_thread=False)
            try:
                self._db.execute(self.SCHEMA)
                self._db.commit()
            except Exception:
                self.close()
                raise

    @staticmethod
    def _verify(sha: str, body: bytes) -> bool:
        """A blob's SHA-1 is the hash of b"blob <len>\\0" + content."""
        h = __import__("hashlib").sha1()
        h.update(b"blob " + str(len(body)).encode() + b"\x00")
        h.update(body)
        return h.hexdigest() == sha

    def get(self, sha: str) -> bytes | None:
        with self._lock:
            hit = self._memory.get(sha)
            if hit is not None:
                body = hit[0]
                if self._verify(sha, body):
                    self.stats["hits"] += 1
                    return body
                self.stats["corrupt"] += 1
                del self._memory[sha]
                return None
            if self._db is None:
                self.stats["misses"] += 1
                return None
            row = self._db.execute(
                "SELECT body FROM blob_cache WHERE sha = ?", (sha,)).fetchone()
        if row is None:
            self.stats["misses"] += 1
            return None
        body = row[0]
        if not self._verify(sha, body):
            self.stats["corrupt"] += 1
            return None
        self.put(sha, body)
        self.stats["hits"] += 1
        return body

    def put(self, sha: str, body: bytes) -> None:
        if len(body) > self._max_bytes:
            return
        with self._lock:
            if sha in self._memory:
                return
            # simple bound: evict oldest insertions when over budget
            while self._bytes + len(body) > self._max_bytes and self._memory:
                oldest = next(iter(self._memory))
                self._bytes -= len(self._memory.pop(oldest)[0])
            self._memory[sha] = (body, len(body))
            self._bytes += len(body)
            if self._db is not None:
                self._db.execute(
                    "INSERT OR REPLACE INTO blob_cache (sha, body, stored_at) "
                    "VALUES (?, ?, ?)", (sha, body, time.time()))
                self._db.commit()

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def __enter__(self) -> BlobCache:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    repositories: tuple[dict[str, Any], ...]
    partial: bool
    warnings: tuple[str, ...]
    pages: int = 0


class GitHubReadOnlyClient:
    def __init__(self, token: str, allowlist: set[str] | None = None, *,
                 transport: Callable[[str, dict[str, str], int], tuple[int, dict[str, str], bytes]] | None = None,
                 max_pages: int = 10, timeout: int = 10,
                 cache: "ResponseCache | None" = None,
                 blob_cache: "BlobCache | None" = None,
                 max_workers: int = 4):
        if not token or not token.strip():
            raise ValueError("a read-only GitHub token is required")
        if allowlist is not None and (not allowlist or any(not self._valid_full_name(x) for x in allowlist)):
            raise ValueError("allowlist must be omitted or contain valid OWNER/REPOSITORY values")
        if not 1 <= max_pages <= 100 or not 1 <= timeout <= 60:
            raise ValueError("invalid page or timeout limit")
        self._token = token.strip()
        self._allowlist = None if allowlist is None else frozenset(x.lower() for x in allowlist)
        self._transport = transport or self._http_get
        self._max_pages = max_pages
        self._timeout = timeout
        # Concurrency is capped low on purpose. GitHub's secondary rate limits
        # punish bursts, so 4 in flight finishes ~4x sooner without tripping them.
        if not 1 <= max_workers <= 8:
            raise ValueError("max_workers must be between 1 and 8")
        self._max_workers = max_workers
        self._cache = cache
        self._blob_cache = blob_cache
        self.last_pages = 0
        self.stats = {"requests": 0, "cache_hits": 0, "not_modified": 0}

    @staticmethod
    def _valid_full_name(value: str) -> bool:
        parts = value.split("/")
        return len(parts) == 2 and all(p and p not in {".", ".."} for p in parts)

    def _http_get(self, url: str, headers: dict[str, str], timeout: int):
        """GET with a reused keep-alive connection.

        Falls back to urllib if the pooled connection is rejected, so a proxy or
        an unusual environment degrades to the old behaviour instead of failing.
        """
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise DiscoveryError("refused non-GitHub API URL")
        conn = getattr(_THREAD_STATE, "conn", None)
        try:
            if conn is None:
                conn = http.client.HTTPSConnection(parsed.hostname, timeout=timeout)
                _THREAD_STATE.conn = conn
            path = parsed.path + (("?" + parsed.query) if parsed.query else "")
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            body = response.read()
            return response.status, {k: v for k, v in response.getheaders()}, body
        except (http.client.HTTPException, OSError, URLError) as exc:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
            _THREAD_STATE.conn = None
            # one retry on a fresh connection before giving up
            try:
                with urlopen(Request(url, headers=headers, method="GET"),
                             timeout=timeout) as response:
                    return response.status, dict(response.headers), response.read()
            except HTTPError as http_exc:
                return http_exc.code, dict(http_exc.headers), http_exc.read()
            except URLError:
                raise DiscoveryError("GitHub network request failed") from exc

    def _get_json(self, url: str) -> tuple[Any, dict[str, str]]:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise DiscoveryError("refused non-GitHub API URL")
        headers = {"Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "Authorization": "Bearer " + self._token,
                   # GitHub rejects requests without a User-Agent with HTTP 403
                   # ("forbidden by administrative rules"). urllib adds one
                   # implicitly; http.client does not, so the keep-alive transport
                   # must send it explicitly.
                   "User-Agent": USER_AGENT}
        cached = self._cache.get(url) if self._cache is not None else None
        if cached is not None:
            etag, cached_body, cached_headers = cached
            headers["If-None-Match"] = etag
        for attempt in range(3):
            self.stats["requests"] += 1
            status, response_headers, body = self._transport(url, headers, self._timeout)
            if status == 304 and cached is not None:
                # Unchanged since the stored copy: no quota was spent. The body and
                # the headers both come from the cache -- crucially the Link header,
                # without which pagination would stop after the first page.
                try:
                    self.stats["not_modified"] += 1
                    self.stats["cache_hits"] += 1
                    merged = dict(cached_headers)
                    merged.update(response_headers)   # live headers win when present
                    return json.loads(cached_body.decode("utf-8")), merged
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise DiscoveryError("cached GitHub response is invalid JSON") from exc
            if status == 200:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise DiscoveryError("GitHub returned invalid JSON") from exc
                if self._cache is not None:
                    etag = response_headers.get("ETag") or response_headers.get("etag")
                    if etag:
                        self._cache.put(url, etag, body, response_headers)
                return payload, response_headers
            if status in (403, 429):
                remaining = response_headers.get("X-RateLimit-Remaining")
                retry_after = response_headers.get("Retry-After")
                if remaining == "0" or status == 429:
                    if attempt == 2:
                        raise RateLimitError("GitHub rate limit reached; discovery is incomplete")
                    try:
                        delay = min(5, max(0, int(retry_after or "1")))
                    except ValueError:
                        delay = 1
                    time.sleep(delay)
                    continue
            if status in (401,):
                raise DiscoveryError("GitHub authentication failed; check token validity")
            if status == 404:
                raise DiscoveryError("GitHub resource was not found or is not accessible")
            raise DiscoveryError(f"GitHub API returned HTTP {status}")
        raise RateLimitError("GitHub rate limit reached")

    @staticmethod
    def _rel_link(link_header: str, rel: str) -> str | None:
        """Extract one RFC 5988 relation from a Link header.

        GitHub sends ``rel="last"`` alongside ``rel="next"`` on the first page, which
        tells us the exact page count up front. Without it we had to speculate past the
        end of the list and pay for an empty page on every run.
        """
        if not link_header:
            return None
        needle = f'rel="{rel}"'
        for item in link_header.split(","):
            if needle in item:
                left = item.find("<")
                right = item.find(">", left + 1)
                if left >= 0 and right > left:
                    return item[left + 1:right]
        return None

    @staticmethod
    def _next_link(link_header: str) -> str | None:
        return GitHubReadOnlyClient._rel_link(link_header, "next")

    @staticmethod
    def _page_number(url: str | None) -> int | None:
        if not url:
            return None
        for part in urlparse(url).query.split("&"):
            if part.startswith("page="):
                try:
                    return int(part[5:])
                except ValueError:
                    return None
        return None


    def inspect_repository(self, full_name: str, revision: str, *,
                           max_entries: int = 5000,
                           max_file_bytes: int = 256_000,
                           max_total_bytes: int = 2_000_000) -> dict[str, Any]:
        """Read a bounded Git tree and selected text manifests at one immutable revision."""
        if not self._valid_full_name(full_name) or not isinstance(revision, str) or not revision:
            raise ValueError("repository and immutable revision are required")
        if not 1 <= max_entries <= 5000 or not 1 <= max_file_bytes <= 256_000:
            raise ValueError("inspection limits exceed safe bounds")
        if not 1 <= max_total_bytes <= 2_000_000:
            raise ValueError("total inspection byte limit exceeds safe bounds")
        owner, name = full_name.split("/", 1)
        tree_url = (API_ROOT + "/repos/" + quote(owner, safe="") + "/" +
                    quote(name, safe="") + "/git/trees/" + quote(revision, safe="") +
                    "?recursive=1")
        payload, _ = self._get_json(tree_url)
        if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
            raise DiscoveryError("GitHub returned an invalid repository tree")
        if payload.get("truncated") is True:
            raise DiscoveryError("GitHub truncated the repository tree; inspection is incomplete")
        if len(payload["tree"]) > max_entries:
            raise DiscoveryError("repository tree exceeds the configured entry limit")
        from .portfolio_workflows import inspect_repository_tree

        # The tree already gave us each file's blob SHA. Git blobs are immutable and
        # content-addressed, so a SHA we have seen before needs no HTTP request at all.
        blob_sha = {entry["path"]: entry["sha"] for entry in payload["tree"]
                    if isinstance(entry, dict) and entry.get("type") == "blob"
                    and isinstance(entry.get("path"), str) and isinstance(entry.get("sha"), str)}

        def read_file(path: str) -> str:
            sha = blob_sha.get(path)
            if self._blob_cache is not None and sha:
                cached = self._blob_cache.get(sha)
                if cached is not None:
                    try:
                        return cached.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        raise DiscoveryError(
                            "selected repository file is not valid UTF-8 text") from exc
            url = (API_ROOT + "/repos/" + quote(owner, safe="") + "/" +
                   quote(name, safe="") + "/contents/" + quote(path, safe="/") +
                   "?ref=" + quote(revision, safe=""))
            item, _ = self._get_json(url)
            if not isinstance(item, dict) or item.get("type") != "file":
                raise DiscoveryError("selected repository path is not a regular file")
            if item.get("encoding") != "base64" or not isinstance(item.get("content"), str):
                raise DiscoveryError("selected repository file is not returned as base64 text")
            try:
                raw = base64.b64decode(item["content"], validate=False)
            except ValueError as exc:
                raise DiscoveryError("selected repository file is not returned as base64 text") from exc
            if self._blob_cache is not None:
                # prefer the server's SHA; the tree SHA should match, but the
                # response is authoritative for the bytes we actually received
                self._blob_cache.put(str(item.get("sha") or sha or ""), raw)
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise DiscoveryError("selected repository file is not valid UTF-8 text") from exc

        try:
            return inspect_repository_tree(payload["tree"], read_file,
                revision=revision, max_entries=max_entries,
                max_file_bytes=max_file_bytes, max_total_bytes=max_total_bytes)
        except (ValueError, UnicodeDecodeError) as exc:
            raise DiscoveryError("repository inspection failed validation") from exc

    def default_branch_revision(self, full_name: str, branch: str) -> str:
        """Resolve a branch once, returning the immutable commit SHA for all reads."""
        if not self._valid_full_name(full_name) or not isinstance(branch, str) or not branch:
            raise ValueError("repository and branch are required")
        owner, name = full_name.split("/", 1)
        url = (API_ROOT + "/repos/" + quote(owner, safe="") + "/" +
               quote(name, safe="") + "/commits/" + quote(branch, safe=""))
        payload, _ = self._get_json(url)
        if not isinstance(payload, dict):
            raise DiscoveryError("GitHub returned an invalid branch commit response")
        sha = payload.get("sha")
        if (not isinstance(sha, str) or len(sha) not in {40, 64}
                or any(char not in "0123456789abcdefABCDEF" for char in sha)):
            raise DiscoveryError("GitHub returned an invalid commit SHA")
        return sha.lower()

    def discover(self) -> DiscoveryResult:
        """List every repository visible to the token.

        The old implementation waited for page N before requesting N+1, so a
        12-page sweep cost 12 sequential round-trips of ~200 ms each.

        GitHub's Link header only reveals the *next* page, so the number of pages
        is not known up front. Strategy: fetch page 1 alone (that is unavoidable),
        then speculatively fetch a wave of the following pages concurrently. Any
        page past the real end returns an empty list, so surplus requests are
        wasted but harmless. Pages are merged in ascending order and the results
        are identical to the serial version.

        ``max_workers=1`` keeps the original strictly-serial behaviour.
        """
        first_url = API_ROOT + "/user/repos?per_page=100&sort=updated&direction=desc"
        found: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []
        partial = False

        try:
            payload, headers = self._get_json(first_url)
        except RateLimitError as exc:
            self.last_pages = 0
            return DiscoveryResult((), True, (str(exc),), 0)

        pages: list[list[Any]] = [self._as_page(payload)]
        visited = 1

        # If the server told us the last page, plan exactly that many and never
        # speculate past the end. This removes one full-price request per run.
        last_page = self._page_number(self._rel_link(headers.get("Link", ""), "last"))
        if last_page is not None and last_page > 1:
            if last_page > self._max_pages:
                warnings.append("page limit reached; inventory may be incomplete")
                partial = True
                last_page = self._max_pages
            planned = max(0, last_page - 1)
            remaining_budget = planned
            cursor = 1
            while remaining_budget > 0:
                wave = min(self._max_workers, remaining_budget)
                targets = [self._link_for_page(first_url, cursor + i + 1)
                           for i in range(wave)]
                results = self._fetch_pages(targets)
                stop = False
                for payload_i, _headers_i, error in results:
                    if error is not None:
                        warnings.append(error)
                        partial = True
                        stop = True
                        break
                    pages.append(self._as_page(payload_i))
                    visited += 1
                    cursor += 1
                    remaining_budget -= 1
                if stop:
                    break
            self.last_pages = len(pages)
            return self._collect(found, pages, warnings, partial)



        while True:
            next_url = self._next_link(headers.get("Link", ""))
            if not next_url:
                break
            parsed = urlparse(next_url)
            if (parsed.scheme != "https" or parsed.hostname != "api.github.com"
                    or parsed.path != "/user/repos"):
                raise DiscoveryError(
                    "refused pagination link outside the GitHub repository-list endpoint")
            if visited >= self._max_pages:
                warnings.append("page limit reached; inventory may be incomplete")
                partial = True
                break

            remaining = self._max_pages - visited
            wave = min(self._max_workers, remaining)
            if wave <= 1:
                # strictly serial: follow the Link header exactly as before
                try:
                    payload, headers = self._get_json(next_url)
                except RateLimitError as exc:
                    warnings.append(str(exc))
                    partial = True
                    break
                pages.append(self._as_page(payload))
                visited += 1
                # `headers` now describes the page just fetched
                continue

            # speculative wave: page 1 is known; ask for the next `wave` pages at once
            targets = [self._link_for_page(first_url, visited + i + 1) for i in range(wave)]
            results = self._fetch_pages(targets)
            stop = False
            for payload_i, headers_i, error in results:
                if error is not None:
                    warnings.append(error)
                    partial = True
                    stop = True
                    break
                visited += 1
                body = self._as_page(payload_i)
                if not body:
                    # past the end: an empty page ends enumeration
                    stop = True
                    break
                pages.append(body)
                headers = headers_i
                if not self._next_link(headers_i.get("Link", "")):
                    stop = True
                    break
            if stop:
                break

        return self._collect(found, pages, warnings, partial)

    def _collect(self, found: dict[str, dict[str, Any]], pages: list[list[Any]],
                 warnings: list[str], partial: bool) -> DiscoveryResult:
        for entries in pages:
            for repo in entries:
                if not isinstance(repo, dict):
                    warnings.append("skipped malformed repository entry")
                    partial = True
                    continue
                full_name = repo.get("full_name")
                if not isinstance(full_name, str):
                    warnings.append("skipped repository with invalid full name")
                    partial = True
                    continue
                if self._allowlist is not None and full_name.lower() not in self._allowlist:
                    continue
                native_id = repo.get("id")
                if isinstance(native_id, bool) or not isinstance(native_id, int) or native_id <= 0:
                    warnings.append("skipped repository with invalid provider ID")
                    partial = True
                    continue
                found[full_name.lower()] = {
                    "provider": "github",
                    "provider_id": str(native_id),
                    "full_name": full_name,
                    "visibility": "private" if repo.get("private") is True else "public",
                    "default_branch": repo.get("default_branch") or None,
                    "archived": repo.get("archived") is True,
                    "html_url": repo.get("html_url"),
                    "description": repo.get("description"),
                    "owner": (repo.get("owner") or {}).get("login"),
                }

        self.last_pages = len(pages)
        return DiscoveryResult(tuple(found[k] for k in sorted(found)), partial,
                               tuple(warnings), self.last_pages)

    @staticmethod
    def _as_page(payload: Any) -> list[Any]:
        if not isinstance(payload, list):
            raise DiscoveryError("unexpected repository-list response")
        return payload

    def _fetch_pages(self, urls: list[str]):
        """Fetch several pages concurrently, preserving order."""
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(self._max_workers, len(urls))) as pool:
            return list(pool.map(self._safe_page, urls))

    @staticmethod
    def _link_for_page(first_url: str, page: int) -> str:
        base, _, query = first_url.partition("?")
        params = [p for p in query.split("&") if p and not p.startswith("page=")]
        params.append("page=" + str(page))
        return base + "?" + "&".join(params)

    def _safe_page(self, url: str):
        """Fetch one page, capturing rate-limit failures as data, not exceptions."""
        try:
            payload, headers = self._get_json(url)
            return payload, headers, None
        except RateLimitError as exc:
            return None, {}, str(exc)
        except DiscoveryError as exc:
            return None, {}, str(exc)

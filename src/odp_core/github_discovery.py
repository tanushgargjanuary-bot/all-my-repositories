"""Read-only GitHub repository discovery.

The client exposes GET-only methods. It can discover every repository visible
to the authenticated identity or a selected allowlist. It never clones,
downloads source, creates refs, opens PRs or writes to GitHub.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


API_ROOT = "https://api.github.com"


class DiscoveryError(Exception):
    pass


class RateLimitError(DiscoveryError):
    pass


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    repositories: tuple[dict[str, Any], ...]
    partial: bool
    warnings: tuple[str, ...]


class GitHubReadOnlyClient:
    def __init__(self, token: str, allowlist: set[str] | None = None, *,
                 transport: Callable[[str, dict[str, str], int], tuple[int, dict[str, str], bytes]] | None = None,
                 max_pages: int = 10, timeout: int = 10):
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

    @staticmethod
    def _valid_full_name(value: str) -> bool:
        parts = value.split("/")
        return len(parts) == 2 and all(p and p not in {".", ".."} for p in parts)

    def _http_get(self, url: str, headers: dict[str, str], timeout: int):
        req = Request(url, headers=headers, method="GET")
        try:
            with urlopen(req, timeout=timeout) as response:
                return response.status, dict(response.headers), response.read()
        except HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()
        except URLError as exc:
            raise DiscoveryError("GitHub network request failed") from exc

    def _get_json(self, url: str) -> tuple[Any, dict[str, str]]:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise DiscoveryError("refused non-GitHub API URL")
        headers = {"Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "Authorization": "Bearer " + self._token}
        for attempt in range(3):
            status, response_headers, body = self._transport(url, headers, self._timeout)
            if status == 200:
                try:
                    return json.loads(body.decode("utf-8")), response_headers
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise DiscoveryError("GitHub returned invalid JSON") from exc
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
    def _next_link(link_header: str) -> str | None:
        for item in link_header.split(","):
            if 'rel="next"' in item:
                left = item.find("<")
                right = item.find(">", left + 1)
                if left >= 0 and right > left:
                    return item[left + 1:right]
        return None

    def discover(self) -> DiscoveryResult:
        url = API_ROOT + "/user/repos?per_page=100&sort=updated&direction=desc"
        found: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []
        partial = False
        for page in range(self._max_pages):
            try:
                payload, headers = self._get_json(url)
            except RateLimitError as exc:
                warnings.append(str(exc))
                partial = True
                break
            if not isinstance(payload, list):
                raise DiscoveryError("unexpected repository-list response")
            for repo in payload:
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
            next_url = self._next_link(headers.get("Link", ""))
            if not next_url:
                break
            parsed = urlparse(next_url)
            if parsed.scheme != "https" or parsed.hostname != "api.github.com" or parsed.path != "/user/repos":
                raise DiscoveryError("refused pagination link outside the GitHub repository-list endpoint")
            if page == self._max_pages - 1:
                warnings.append("page limit reached; inventory may be incomplete")
                partial = True
                break
            url = next_url
        return DiscoveryResult(tuple(found[k] for k in sorted(found)), partial, tuple(warnings))

"""Read-only GitHub repository discovery.

The client exposes GET-only methods. It can discover every repository visible
to the authenticated identity or a selected allowlist. It never clones,
downloads source, creates refs, opens PRs or writes to GitHub.
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

API_ROOT = "https://api.github.com"
MAX_RESPONSE_BYTES = 5_000_000


class DiscoveryError(Exception):
    pass


class RateLimitError(DiscoveryError):
    pass


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    repositories: tuple[dict[str, Any], ...]
    partial: bool
    warnings: tuple[str, ...]
    # Non-secret credential scope used for scan history. Never contains the token.
    identity: str = "unknown"
    # Pages actually requested, as distinct from the configured page ceiling.
    pages_fetched: int = 0


class GitHubReadOnlyClient:
    def __init__(
        self,
        token: str,
        allowlist: set[str] | None = None,
        *,
        transport: Callable[[str, dict[str, str], int], tuple[int, dict[str, str], bytes]]
        | None = None,
        max_pages: int = 10,
        timeout: int = 10,
        credential_source: str | None = None,
    ):
        if credential_source not in {None, "github-cli"}:
            raise ValueError("unsupported credential source")
        if not token or not token.strip():
            raise ValueError("a read-only GitHub token is required")
        if allowlist is not None and (
            not allowlist or any(not self._valid_full_name(x) for x in allowlist)
        ):
            raise ValueError("allowlist must be omitted or contain valid OWNER/REPOSITORY values")
        if not 1 <= max_pages <= 100 or not 1 <= timeout <= 60:
            raise ValueError("invalid page or timeout limit")
        self._token = token.strip()
        self._allowlist = None if allowlist is None else frozenset(x.lower() for x in allowlist)
        self._transport = transport or self._http_get
        self._max_pages = max_pages
        self._timeout = timeout
        self._credential_source = credential_source

    def credential_identity(self) -> str:
        """Non-secret description of the credential scope, safe for scan history.

        Derived from token shape only. Token values are never stored, logged or returned.
        """
        token = self._token
        if self._credential_source is not None:
            kind = self._credential_source
        elif token.startswith("github_pat_"):
            kind = "fine-grained-pat"
        elif token.startswith("ghp_"):
            kind = "pat"
        elif token.startswith("gho_"):
            kind = "oauth-app"
        elif token.startswith("ghs_"):
            kind = "app-installation"
        elif token.startswith("ghu_"):
            kind = "user-to-server"
        else:
            kind = "unknown-token"
        scope = (
            "allowlist:" + ",".join(sorted(self._allowlist))
            if self._allowlist
            else "all-accessible"
        )
        if len(scope) > 200:
            scope = scope[:197] + "..."
        return f"{kind}|{scope}"

    def connection_status(self) -> dict[str, Any]:
        """Verify the credential with a read-only request and return safe account metadata."""
        payload, headers = self._get_json(API_ROOT + "/user")
        if not isinstance(payload, dict):
            raise DiscoveryError("GitHub returned an invalid authenticated-user response")
        login = payload.get("login")
        if not isinstance(login, str) or not login or len(login) > 39 or "\\n" in login:
            raise DiscoveryError("GitHub returned an invalid authenticated-user identity")
        scope_header = headers.get("X-OAuth-Scopes", "")
        scopes = [scope.strip() for scope in scope_header.split(",") if scope.strip()]
        return {
            "login": login,
            "reported_scopes": scopes,
            "credential_identity": self.credential_identity(),
        }

    COMMIT_SHA_LENGTH = 40
    _HEX_DIGITS = frozenset("0123456789abcdef")

    @classmethod
    def is_commit_sha(cls, value: object) -> bool:
        """True only for a lowercase 40-character hexadecimal Git commit SHA.

        Branch names, tags, ``HEAD`` and abbreviated SHAs are rejected: pinning to them
        does not identify an immutable revision, so a later read could observe different
        content than the recorded snapshot claims.
        """
        return (
            isinstance(value, str)
            and len(value) == cls.COMMIT_SHA_LENGTH
            and all(character in cls._HEX_DIGITS for character in value)
        )

    @staticmethod
    def _valid_full_name(value: str) -> bool:
        parts = value.split("/")
        return len(parts) == 2 and all(p and p not in {".", ".."} for p in parts)

    def _http_get(
        self, url: str, headers: dict[str, str], timeout: int
    ) -> tuple[int, dict[str, str], bytes]:
        # The URL scheme and host are validated by _get_json() before this is reached, so
        # only https://api.github.com can arrive here. urlopen is intentional.
        req = Request(url, headers=headers, method="GET")  # noqa: S310
        try:
            with urlopen(req, timeout=timeout) as response:  # noqa: S310
                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise DiscoveryError("GitHub response exceeded the 5 MB safety limit")
                return response.status, dict(response.headers), body
        except HTTPError as exc:
            body = exc.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise DiscoveryError("GitHub response exceeded the 5 MB safety limit") from exc
            return exc.code, dict(exc.headers), body
        except URLError as exc:
            raise DiscoveryError("GitHub network request failed") from exc

    def _get_json(self, url: str) -> tuple[Any, dict[str, str]]:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise DiscoveryError("refused non-GitHub API URL")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": "Bearer " + self._token,
        }
        for attempt in range(3):
            status, response_headers, body = self._transport(url, headers, self._timeout)
            if not isinstance(body, bytes):
                raise DiscoveryError("GitHub returned a non-byte response body")
            if len(body) > MAX_RESPONSE_BYTES:
                raise DiscoveryError("GitHub response exceeded the 5 MB safety limit")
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
                    return item[left + 1 : right]
        return None

    def default_branch_revision(self, full_name: str, branch: str) -> str:
        """Resolve a branch name to one commit SHA so later reads are immutable."""
        if not self._valid_full_name(full_name) or not branch:
            raise ValueError("repository and branch are required")
        owner, name = full_name.split("/", 1)
        url = (
            API_ROOT
            + "/repos/"
            + quote(owner, safe="")
            + "/"
            + quote(name, safe="")
            + "/commits/"
            + quote(branch, safe="")
        )
        payload, _ = self._get_json(url)
        if not isinstance(payload, dict) or not isinstance(payload.get("sha"), str):
            raise DiscoveryError("GitHub returned an invalid commit reference")
        sha = payload["sha"]
        if not self.is_commit_sha(sha):
            raise DiscoveryError("GitHub returned a malformed commit SHA")
        return cast(str, sha)

    def inspect_repository(
        self,
        full_name: str,
        revision: str,
        *,
        max_entries: int = 5000,
        max_file_bytes: int = 256_000,
        max_total_bytes: int = 2_000_000,
    ) -> dict[str, Any]:
        """Read a bounded Git tree and selected text manifests at one immutable revision."""
        if not self._valid_full_name(full_name):
            raise ValueError("repository must be OWNER/REPOSITORY")
        if not self.is_commit_sha(revision):
            raise ValueError(
                "revision must be a full 40-character commit SHA; branch names, tags "
                "and abbreviated SHAs are not immutable references"
            )
        if not 1 <= max_entries <= 5000 or not 1 <= max_file_bytes <= 256_000:
            raise ValueError("inspection limits exceed safe bounds")
        if not 1 <= max_total_bytes <= 2_000_000:
            raise ValueError("total inspection byte limit exceeds safe bounds")
        owner, name = full_name.split("/", 1)
        tree_url = (
            API_ROOT
            + "/repos/"
            + quote(owner, safe="")
            + "/"
            + quote(name, safe="")
            + "/git/trees/"
            + quote(revision, safe="")
            + "?recursive=1"
        )
        payload, _ = self._get_json(tree_url)
        if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
            raise DiscoveryError("GitHub returned an invalid repository tree")
        if payload.get("truncated") is True:
            raise DiscoveryError("GitHub truncated the repository tree; inspection is incomplete")
        if len(payload["tree"]) > max_entries:
            raise DiscoveryError("repository tree exceeds the configured entry limit")
        from .portfolio_workflows import inspect_repository_tree

        def read_file(path: str) -> str:
            url = (
                API_ROOT
                + "/repos/"
                + quote(owner, safe="")
                + "/"
                + quote(name, safe="")
                + "/contents/"
                + quote(path, safe="/")
                + "?ref="
                + quote(revision, safe="")
            )
            item, _ = self._get_json(url)
            if not isinstance(item, dict) or item.get("type") != "file":
                raise DiscoveryError("selected repository path is not a regular file")
            if item.get("encoding") != "base64" or not isinstance(item.get("content"), str):
                raise DiscoveryError("selected repository file is not returned as base64 text")
            try:
                raw = base64.b64decode(item["content"], validate=False)
                return raw.decode("utf-8")
            except (ValueError, UnicodeDecodeError) as exc:
                raise DiscoveryError("selected repository file is not valid UTF-8 text") from exc

        try:
            return inspect_repository_tree(
                payload["tree"],
                read_file,
                revision=revision,
                max_entries=max_entries,
                max_file_bytes=max_file_bytes,
                max_total_bytes=max_total_bytes,
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise DiscoveryError("repository inspection failed validation") from exc

    def discover(self) -> DiscoveryResult:
        url = API_ROOT + "/user/repos?per_page=100&sort=updated&direction=desc"
        found: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []
        partial = False
        pages_fetched = 0
        for page in range(self._max_pages):
            try:
                payload, headers = self._get_json(url)
                pages_fetched += 1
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
            if (
                parsed.scheme != "https"
                or parsed.hostname != "api.github.com"
                or parsed.path != "/user/repos"
            ):
                raise DiscoveryError(
                    "refused pagination link outside the GitHub repository-list endpoint"
                )
            if page == self._max_pages - 1:
                warnings.append("page limit reached; inventory may be incomplete")
                partial = True
                break
            url = next_url
        return DiscoveryResult(
            tuple(found[k] for k in sorted(found)),
            partial,
            tuple(warnings),
            self.credential_identity(),
            pages_fetched,
        )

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
from urllib.request import HTTPRedirectHandler, Request, build_opener

API_ROOT = "https://api.github.com"
MAX_RESPONSE_BYTES = 5_000_000


class DiscoveryError(Exception):
    pass


class RateLimitError(DiscoveryError):
    pass


class GitHubPermissionError(DiscoveryError):
    """GitHub authenticated the request but denied access to a protected resource."""


class TransientDiscoveryError(DiscoveryError):
    """A retryable transport failure: timeout, DNS, connection reset or 5xx response."""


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
        sleep: Callable[[float], None] | None = None,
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
        self._sleep = sleep or (lambda seconds: time.sleep(seconds))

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
        if (
            not isinstance(login, str)
            or not login
            or len(login) > 39
            or any(ord(character) < 32 or ord(character) == 127 for character in login)
        ):
            raise DiscoveryError("GitHub returned an invalid authenticated-user identity")
        scope_header = headers.get("X-OAuth-Scopes", "")
        scopes = [scope.strip() for scope in scope_header.split(",") if scope.strip()]
        return {
            "login": login,
            "reported_scopes": scopes,
            "credential_identity": self.credential_identity(),
        }

    def check_default_branch_protection(self, full_name: str) -> dict[str, Any]:
        """Read protection settings; never enables or performs a write operation.

        A branch is considered ready for a future draft-PR pipeline only when classic
        protection demonstrably requires a review and status checks, enforces rules for
        administrators, and blocks force-pushes and deletion. Ruleset visibility is
        reported separately; ruleset-only protection is not treated as a verified pass.
        """
        if not self._valid_full_name(full_name):
            raise ValueError("repository must be OWNER/REPOSITORY")
        owner, name = full_name.split("/", 1)
        repo_url = f"{API_ROOT}/repos/{quote(owner, safe='')}/{quote(name, safe='')}"
        repository, _ = self._get_json(repo_url)
        if not isinstance(repository, dict):
            raise DiscoveryError("GitHub returned an invalid repository response")
        branch = repository.get("default_branch")
        if (
            not isinstance(branch, str)
            or not branch
            or len(branch) > 255
            or any(ord(char) < 32 or ord(char) == 127 for char in branch)
        ):
            raise DiscoveryError("GitHub returned an invalid default branch name")
        branch_path = quote(branch, safe="")
        branch_url = f"{repo_url}/branches/{branch_path}"
        branch_data, _ = self._get_json(branch_url)
        if not isinstance(branch_data, dict) or not isinstance(branch_data.get("protected"), bool):
            raise DiscoveryError("GitHub returned invalid default-branch protection metadata")
        branch_protected = branch_data["protected"]

        classic_url = branch_url + "/protection"
        classic = None
        classic_access = "available"
        try:
            classic, _ = self._get_json(classic_url, allow_not_found=True)
        except GitHubPermissionError:
            classic_access = "denied"

        rules_url = f"{repo_url}/rules/branches/{branch_path}"
        rules: list[dict[str, Any]] | None = None
        ruleset_access = "available"
        try:
            rules_payload, _ = self._get_json(rules_url, allow_not_found=True)
        except GitHubPermissionError:
            rules_payload = None
            ruleset_access = "denied"
        if ruleset_access == "available":
            if rules_payload is None:
                rules = []
            elif isinstance(rules_payload, list) and all(
                isinstance(item, dict) and isinstance(item.get("type"), str)
                for item in rules_payload
            ):
                rules = rules_payload
            else:
                raise DiscoveryError("GitHub returned invalid branch-ruleset data")

        result: dict[str, Any] = {
            "repository": full_name,
            "default_branch": branch,
            "branch_api_protected": branch_protected,
            "classic_protection_access": classic_access,
            "ruleset_visibility": ruleset_access,
            "ruleset_rule_types": sorted({item["type"] for item in rules or []}),
            "requirements": {},
            "preflight": "unverified",
            "blocking_reasons": [],
            "write_operations_enabled": False,
            "scope_note": (
                "Read-only diagnostic only. A passing preflight is not authorization to write, "
                "push, open a pull request, merge, or deploy."
            ),
        }

        if classic_access == "denied":
            result["blocking_reasons"] = [
                (
                    "Classic branch-protection details were denied; request repository "
                    "Administration: read permission or verify settings manually."
                )
            ]
            return result
        if classic is None:
            if not branch_protected and rules == []:
                result["preflight"] = "blocked"
                result["blocking_reasons"] = [
                    (
                        f"Default branch {branch!r} has no visible classic protection "
                        "or applicable rulesets."
                    )
                ]
            elif rules is None:
                result["blocking_reasons"] = [
                    (
                        "Classic protection is absent and ruleset visibility is unavailable; "
                        "protection cannot be verified."
                    )
                ]
            else:
                result["blocking_reasons"] = [
                    (
                        "Protection may be supplied by a ruleset, but this preflight does not "
                        "verify ruleset bypass actors or treat ruleset-only settings as a pass."
                    )
                ]
            return result
        if not isinstance(classic, dict):
            raise DiscoveryError("GitHub returned invalid classic branch-protection data")
        if not branch_protected:
            result["blocking_reasons"] = [
                (
                    "Branch metadata says the default branch is not protected, but the protection "
                    "endpoint returned settings; refusing to infer a safe state."
                )
            ]
            return result

        checks = classic.get("required_status_checks")
        if checks is None:
            check_count = 0
        elif isinstance(checks, dict):
            contexts = checks.get("contexts", [])
            named_checks = checks.get("checks", [])
            if contexts is None:
                contexts = []
            if named_checks is None:
                named_checks = []
            if (
                not isinstance(contexts, list)
                or not all(isinstance(context, str) and context for context in contexts)
                or not isinstance(named_checks, list)
                or not all(
                    isinstance(check, dict)
                    and isinstance(check.get("context"), str)
                    and check["context"]
                    for check in named_checks
                )
            ):
                raise DiscoveryError("GitHub returned malformed required-status-check settings")
            check_count = len(contexts) + len(named_checks)
        else:
            raise DiscoveryError("GitHub returned malformed required-status-check settings")

        reviews = classic.get("required_pull_request_reviews")
        if reviews is None:
            approval_count = 0
        elif isinstance(reviews, dict):
            approval_count = reviews.get("required_approving_review_count", 0)
            if (
                isinstance(approval_count, bool)
                or not isinstance(approval_count, int)
                or approval_count < 0
            ):
                raise DiscoveryError("GitHub returned malformed required-review settings")
        else:
            raise DiscoveryError("GitHub returned malformed required-review settings")

        def enabled(name: str) -> bool | None:
            setting = classic.get(name)
            if not isinstance(setting, dict) or not isinstance(setting.get("enabled"), bool):
                return None
            return cast(bool, setting["enabled"])

        admins_enforced = enabled("enforce_admins")
        force_pushes_allowed = enabled("allow_force_pushes")
        deletions_allowed = enabled("allow_deletions")
        requirements = {
            "required_approval_count": approval_count,
            "review_required": approval_count >= 1,
            "required_status_check_count": check_count,
            "status_checks_required": check_count > 0,
            "administrators_enforced": admins_enforced is True,
            "force_pushes_blocked": force_pushes_allowed is False,
            "deletions_blocked": deletions_allowed is False,
        }
        result["requirements"] = requirements
        failures = [
            name
            for name, passed in (
                ("at least one approving review is required", requirements["review_required"]),
                (
                    "at least one required status check is configured",
                    requirements["status_checks_required"],
                ),
                ("rules are enforced for administrators", requirements["administrators_enforced"]),
                ("force pushes are disabled", requirements["force_pushes_blocked"]),
                ("branch deletion is disabled", requirements["deletions_blocked"]),
            )
            if not passed
        ]
        result["preflight"] = "ready" if not failures else "blocked"
        result["blocking_reasons"] = failures
        if rules is None:
            result["ruleset_note"] = (
                "Applicable rulesets could not be inspected with this credential."
            )
        return result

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
        # The URL scheme and host are validated by _get_json() before this is reached.
        # Redirects are refused rather than followed: urllib re-sends every request header
        # (including Authorization) to the redirect target, which would route the token to
        # a host this class never validated.
        req = Request(url, headers=headers, method="GET")  # noqa: S310
        try:
            with self._open(req, timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise DiscoveryError("GitHub response exceeded the 5 MB safety limit")
                return int(response.status), dict(response.headers), body
        except HTTPError as exc:
            body = exc.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise DiscoveryError("GitHub response exceeded the 5 MB safety limit") from exc
            return exc.code, dict(exc.headers), body
        except (URLError, TimeoutError, OSError) as exc:
            raise TransientDiscoveryError("GitHub network request failed") from exc

    def _open(self, request: Request, timeout: int) -> Any:
        """Perform one HTTP GET. Separate so tests can substitute a fake response."""
        return self._opener().open(request, timeout=timeout)

    @staticmethod
    def _opener() -> Any:
        """A urllib opener that refuses redirects instead of forwarding the token."""

        class _NoRedirect(HTTPRedirectHandler):
            def redirect_request(
                self,
                req: Request,
                fp: Any,
                code: int,
                msg: str,
                headers: Any,
                newurl: str,
            ) -> None:
                raise DiscoveryError("refused a redirect from the GitHub API")

        return build_opener(_NoRedirect)

    def _get_json(self, url: str, *, allow_not_found: bool = False) -> tuple[Any, dict[str, str]]:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.github.com":
            raise DiscoveryError("refused non-GitHub API URL")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": "Bearer " + self._token,
        }
        attempts = 3
        for attempt in range(attempts):
            last_attempt = attempt == attempts - 1
            try:
                status, response_headers, body = self._transport(url, headers, self._timeout)
            except TransientDiscoveryError:
                # Timeouts, DNS failures, connection resets and 5xx responses are worth a
                # bounded retry: one blip must not discard a hundred-repository run.
                if last_attempt:
                    raise
                self._sleep(self._backoff(attempt))
                continue
            if not isinstance(body, bytes):
                raise DiscoveryError("GitHub returned a non-byte response body")
            if len(body) > MAX_RESPONSE_BYTES:
                raise DiscoveryError("GitHub response exceeded the 5 MB safety limit")
            if status == 200:
                try:
                    return json.loads(body.decode("utf-8")), response_headers
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise DiscoveryError("GitHub returned invalid JSON") from exc
            if status in (500, 502, 503, 504):
                if last_attempt:
                    raise TransientDiscoveryError(
                        f"GitHub API returned HTTP {status} after {attempts} attempts"
                    )
                self._sleep(self._backoff(attempt))
                continue
            if status in (403, 429):
                remaining = response_headers.get("X-RateLimit-Remaining")
                retry_after = response_headers.get("Retry-After")
                # A 403 with Retry-After and quota remaining is GitHub's *secondary* rate
                # limit. It is retryable, and must not be reported as a permission denial.
                exhausted = remaining == "0" or status == 429
                secondary = retry_after is not None and not exhausted
                if exhausted or secondary:
                    if last_attempt:
                        raise RateLimitError("GitHub rate limit reached; discovery is incomplete")
                    self._sleep(self._retry_delay(retry_after, attempt))
                    continue
            if status == 401:
                raise DiscoveryError("GitHub authentication failed; check token validity")
            if status == 403:
                raise GitHubPermissionError(
                    "GitHub denied access to this resource; repository administration read "
                    "permission may be required"
                )
            if status == 404:
                if allow_not_found:
                    return None, response_headers
                raise DiscoveryError("GitHub resource was not found or is not accessible")
            raise DiscoveryError(f"GitHub API returned HTTP {status}")
        raise RateLimitError("GitHub rate limit reached")

    @staticmethod
    def _backoff(attempt: int) -> float:
        """Deterministic, bounded exponential backoff: 1s, 2s, 4s."""
        return float(min(2**attempt, 4))

    @staticmethod
    def _retry_delay(retry_after: str | None, attempt: int) -> float:
        try:
            return float(min(30, max(0, int(retry_after or "1"))))
        except (TypeError, ValueError):
            return float(min(2**attempt, 4))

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

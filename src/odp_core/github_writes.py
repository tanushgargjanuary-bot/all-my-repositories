"""Explicitly approved GitHub branch-and-pull-request publishing.

This adapter never updates a protected/base branch and never merges a pull request.
It creates a commit whose sole parent is the approved base revision, creates a new
branch (failing if that branch already exists), and opens a draft pull request.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from odp_core.portfolio_workflows import PortfolioWorkflowStore, RevisionConflict, WorkflowError


class GitHubWriteError(WorkflowError):
    """A GitHub write operation failed or needs operator reconciliation."""


class GitHubPullRequestAdapter:
    """Narrow GitHub publisher for approved file patches. It only creates draft PRs.

    The token stays in this trusted process. Agent code receives neither the token
    nor this adapter. A resource ID must map to one explicitly allowed repository.
    """

    def __init__(
        self,
        token: str,
        repositories: Mapping[str, str],
        *,
        transport: Callable[[str, str, Mapping[str, str], bytes | None, int], tuple[int, bytes]] | None = None,
        timeout: int = 20,
        branch_prefix: str = "odp",
    ) -> None:
        if not token or not token.strip():
            raise ValueError("a GitHub write token is required")
        if not repositories or any(
            not resource_id or not self._valid_repository(name)
            for resource_id, name in repositories.items()
        ):
            raise ValueError("repository map must contain valid resource IDs and OWNER/REPOSITORY names")
        if not 1 <= timeout <= 60:
            raise ValueError("timeout must be between 1 and 60 seconds")
        if not re.fullmatch(r"[a-zA-Z0-9._-]{1,24}", branch_prefix):
            raise ValueError("invalid branch prefix")
        self._token = token.strip()
        self._repositories = dict(repositories)
        self._timeout = timeout
        self._branch_prefix = branch_prefix
        self._transport = transport or self._http

    @staticmethod
    def _valid_repository(value: str) -> bool:
        parts = value.split("/")
        return len(parts) == 2 and all(
            re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) and part not in {".", ".."}
            for part in parts
        )

    def _http(
        self, method: str, url: str, headers: Mapping[str, str],
        body: bytes | None, timeout: int,
    ) -> tuple[int, bytes]:
        request = Request(url, data=body, headers=dict(headers), method=method)
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.status, response.read()
        except HTTPError as exc:
            return exc.code, exc.read()
        except URLError as exc:
            raise GitHubWriteError("GitHub network request failed") from exc

    def _request(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        url = "https://api.github.com" + path
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "all-my-repositories-control-plane",
        }
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        status, raw = self._transport(method, url, headers, body, self._timeout)
        try:
            result = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GitHubWriteError("GitHub returned an invalid JSON response") from exc
        if not 200 <= status < 300:
            message = result.get("message", "request rejected") if isinstance(result, dict) else "request rejected"
            raise GitHubWriteError(f"GitHub API {method} failed ({status}): {message}")
        if not isinstance(result, dict):
            raise GitHubWriteError("GitHub returned an unexpected response shape")
        return result

    def _repository(self, resource_id: str) -> str:
        try:
            return self._repositories[resource_id]
        except KeyError as exc:
            raise GitHubWriteError("resource ID is not in the publisher allowlist") from exc

    def _base(self, resource_id: str) -> tuple[str, str, str]:
        repository = self._repository(resource_id)
        owner, name = repository.split("/", 1)
        metadata = self._request("GET", f"/repos/{quote(owner)}/{quote(name)}")
        branch = metadata.get("default_branch")
        if not isinstance(branch, str) or not branch:
            raise GitHubWriteError("repository has no valid default branch")
        ref = self._request(
            "GET", f"/repos/{quote(owner)}/{quote(name)}/git/ref/heads/{quote(branch, safe='')}"
        )
        sha = ref.get("object", {}).get("sha")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", sha):
            raise GitHubWriteError("GitHub returned an invalid default-branch revision")
        return repository, branch, sha

    def current_revision(self, resource_id: str) -> str:
        return self._base(resource_id)[2]

    def publish_approved_proposal(
        self, store: PortfolioWorkflowStore, proposal_id: str, *,
        title: str, body: str, draft: bool = True,
    ) -> dict[str, Any]:
        """Publish only a proposal already approved by its owner and still in scope."""
        return store.apply_proposal(
            proposal_id=proposal_id,
            current_revision=self.current_revision,
            apply=lambda resource_id, revision, patch: self.apply(
                resource_id, revision, patch, title=title, body=body, draft=draft,
            ),
        )

    def apply(
        self, resource_id: str, base_revision: str, patch: Mapping[str, str],
        *, title: str, body: str, draft: bool = True,
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-fA-F]{40,64}", base_revision or ""):
            raise ValueError("base revision must be a full immutable Git commit SHA")
        if not title.strip() or len(title) > 256:
            raise ValueError("pull request title must contain 1 to 256 characters")
        if len(body) > 20_000:
            raise ValueError("pull request body exceeds 20,000 characters")
        if draft is not True:
            raise ValueError("this publisher creates draft pull requests only")
        safe_patch = self._safe_patch(patch)
        repository, base_branch, current = self._base(resource_id)
        if current.lower() != base_revision.lower():
            raise RevisionConflict("default branch moved after proposal approval; create a fresh proposal")
        owner, name = repository.split("/", 1)
        root = f"/repos/{quote(owner)}/{quote(name)}"
        base_commit = self._request("GET", f"{root}/git/commits/{quote(base_revision)}")
        base_tree = base_commit.get("tree", {}).get("sha")
        if not isinstance(base_tree, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", base_tree):
            raise GitHubWriteError("base commit has no valid tree SHA")

        tree_entries = []
        for path, content in sorted(safe_patch.items()):
            blob = self._request("POST", f"{root}/git/blobs", {
                "content": content, "encoding": "utf-8",
            })
            blob_sha = blob.get("sha")
            if not isinstance(blob_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", blob_sha):
                raise GitHubWriteError("GitHub returned an invalid blob SHA")
            tree_entries.append({
                "path": path, "mode": "100644", "type": "blob", "sha": blob_sha,
            })

        tree = self._request("POST", f"{root}/git/trees", {
            "base_tree": base_tree, "tree": tree_entries,
        })
        tree_sha = tree.get("sha")
        if not isinstance(tree_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", tree_sha):
            raise GitHubWriteError("GitHub returned an invalid tree SHA")
        commit = self._request("POST", f"{root}/git/commits", {
            "message": title, "tree": tree_sha, "parents": [base_revision],
        })
        commit_sha = commit.get("sha")
        if not isinstance(commit_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit_sha):
            raise GitHubWriteError("GitHub returned an invalid commit SHA")

        # A fresh ref is created once. Existing refs are never force-updated.
        branch = f"{self._branch_prefix}/{uuid.uuid4().hex[:16]}"
        self._request("POST", f"{root}/git/refs", {
            "ref": f"refs/heads/{branch}", "sha": commit_sha,
        })
        pr = self._request("POST", f"{root}/pulls", {
            "title": title, "body": body, "head": branch,
            "base": base_branch, "draft": bool(draft),
        })
        return {
            "repository": repository, "branch": branch,
            "base_branch": base_branch, "base_revision": base_revision,
            "commit_sha": commit_sha, "pull_request_number": pr.get("number"),
            "pull_request_url": pr.get("html_url"),
            "draft": bool(pr.get("draft", draft)),
            "merged": False,
        }

    @staticmethod
    def _safe_patch(patch: Mapping[str, str]) -> dict[str, str]:
        if not isinstance(patch, Mapping) or not patch or len(patch) > 100:
            raise ValueError("patch must contain 1 to 100 files")
        safe: dict[str, str] = {}
        total = 0
        for path, content in patch.items():
            if not isinstance(path, str) or not isinstance(content, str):
                raise ValueError("patch paths and contents must be text")
            parts = path.split("/")
            if (
                not path or path.startswith("/") or "\\" in path
                or any(part in {"", ".", ".."} for part in parts)
                or any(ord(char) < 32 or ord(char) == 127 for char in path)
            ):
                raise ValueError(f"unsafe patch path: {path!r}")
            encoded = content.encode("utf-8")
            total += len(encoded)
            safe[path] = content
        if total > 2_000_000:
            raise ValueError("patch exceeds 2 MiB total content limit")
        return safe

"""Governed promotion of bot pull requests across repositories.

Background
----------
The fleet workflows (`dispatch-patch`, `dispatch-bundle`, `rollout-standards`,
`batch-fleet`) used to call `gh pr merge --auto` immediately after opening a pull
request. That bypassed every control in this repository: no permission check, no
lease, no receipt, and no way for a new chat to know what had happened. The owner
delegated merge/deploy/permission actions on 2026-12-05 (ADR 0009), so merges are
allowed without a per-request approval — but they must still be *governed*.

This module is the decision layer. It is pure: given a review state and a policy
file, it returns a decision and a reason. Inputs are supplied by the caller, which
performs the GitHub reads. Keeping the side effects out makes the rule set
testable and keeps the token away from decision code.

What it enforces
----------------
1. Repository deletion is *never* performed by automation. It stays owner-only.
2. A lease must be held (prevents two chats editing the same repository).
3. A merge requires: PR is open, not a draft, mergeable, and every check/gate has
   completed successfully. Unknown states fail closed.
4. A base-revision guard: if the target branch moved past the revision that was
   reviewed, stop and re-review instead of merging something unchecked.

Policy file
-----------
JSON with an explicit allowlist, because "more power" must not mean "every
repository by default":

    {"allow": ["owner/repo-a"], "require_lease": true}

Unknown keys are rejected so a typo cannot silently weaken the policy.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Mapping


class PromotionDenied(RuntimeError):
    """Raised when a merge/close request must not proceed."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}" if detail else reason)


class CheckState(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    PENDING = "pending"
    NONE = "none"


class Decision(StrEnum):
    PROMOTE = "promote"      # merge now
    WAIT = "wait"            # checks still running; retry later
    REJECT = "reject"        # something is wrong; human must look


@dataclass(frozen=True, slots=True)
class MergePolicy:
    allow: frozenset[str]
    require_lease: bool = True

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "MergePolicy":
        # ``//`` is an accepted documentation key so the shared policy file can
        # explain itself without a separate schema.
        unknown = set(data) - {"allow", "require_lease", "//"}
        if unknown:
            raise ValueError("unknown merge policy keys: " + ", ".join(sorted(unknown)))
        allow = data.get("allow")
        if not isinstance(allow, list):
            raise ValueError("merge policy 'allow' must be a list")
        # An empty list is the safe default: automation may merge nothing until
        # the owner adds a repository deliberately.
        cleaned: set[str] = set()
        for item in allow:
            if not isinstance(item, str) or not _valid_repository(item):
                raise ValueError(f"invalid repository in merge policy allowlist: {item!r}")
            cleaned.add(item.casefold())
        require_lease = data.get("require_lease", True)
        if not isinstance(require_lease, bool):
            raise ValueError("merge policy 'require_lease' must be true or false")
        return cls(frozenset(cleaned), require_lease)

    @classmethod
    def from_file(cls, path: str | Path) -> "MergePolicy":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("merge policy must be a JSON object")
        return cls.from_mapping(data)

    def permits(self, repository: str) -> bool:
        return repository.casefold() in self.allow


def _valid_repository(value: str) -> bool:
    parts = value.split("/")
    if len(parts) != 2 or any(not part or part in {".", ".."} for part in parts):
        return False
    return all(
        all(char.isalnum() or char in "_.-" for char in part) for part in parts
    )


@dataclass(frozen=True, slots=True)
class PullRequestState:
    """Facts the caller gathered via read-only GitHub API calls."""

    repository: str
    number: int
    is_draft: bool
    is_open: bool
    mergeable: bool | None
    checks: CheckState
    base_revision_seen: str
    base_revision_now: str
    base_branch: str


def decide_promotion(
    state: PullRequestState,
    policy: MergePolicy,
    *,
    holder: str | None,
    lease_held: bool,
    protected_branches: frozenset[str] = frozenset({"main", "master"}),
) -> tuple[Decision, str]:
    """Return ``(decision, reason)``. Never performs I/O or mutations.

    ``lease_held`` must come from the real lease store, not from the PR author,
    so a stale agent cannot promote work it no longer owns.
    """
    if not _valid_repository(state.repository):
        return Decision.REJECT, "invalid_repository"
    if not policy.permits(state.repository):
        return Decision.REJECT, "repository_not_allowlisted"
    if holder is not None and not lease_held:
        return Decision.REJECT, "lease_not_held"
    if policy.require_lease and holder is None:
        return Decision.REJECT, "lease_required"
    if not state.is_open:
        return Decision.REJECT, "pr_not_open"
    if state.is_draft:
        return Decision.REJECT, "pr_is_draft"
    if state.base_branch in protected_branches and state.base_revision_seen != state.base_revision_now:
        return Decision.REJECT, "base_moved_since_review"
    # A known failure is checked before anything that can only produce WAIT.
    # Order matters: with mergeability unknown and checks failed, answering WAIT
    # tells the caller to retry something that can never succeed, and hides a
    # failure behind a "still working" message.
    if state.checks is CheckState.FAILURE:
        return Decision.REJECT, "checks_failed"
    if state.mergeable is None:
        return Decision.WAIT, "mergeability_unknown"
    if not state.mergeable:
        return Decision.REJECT, "merge_conflict"
    if state.checks is CheckState.PENDING:
        return Decision.WAIT, "checks_pending"
    if state.checks is CheckState.NONE:
        # "No checks configured" is not evidence of correctness.
        return Decision.REJECT, "no_checks_configured"
    return Decision.PROMOTE, "checks_passed"


def assert_not_destructive(command: str) -> None:
    """Refuse destructive GitHub CLI commands in automated paths.

    Repository deletion is owner-only (ADR 0009). This is a last-line guard for
    shell-based automation that builds commands from inputs.
    """
    lowered = command.casefold()
    for forbidden in ("repo delete", "repos delete", "gh repo delete", "--delete-repo"):
        if forbidden in lowered:
            raise PromotionDenied("destructive_command_blocked",
                                  f"'{forbidden}' is owner-only and never automated")

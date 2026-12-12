"""Core domain models: actions, data classes, grants, approvals, and policy decisions."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Final, FrozenSet


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Action(StrEnum):
    READ_METADATA = "read_metadata"
    READ_SOURCE = "read_source"
    LOCAL_ANALYSIS = "local_analysis"
    CREATE_DRAFT = "create_draft"
    CREATE_BRANCH = "create_branch"
    CREATE_PULL_REQUEST = "create_pull_request"
    MODIFY_EXTERNAL = "modify_external"
    MERGE = "merge"
    DEPLOY_PRODUCTION = "deploy_production"
    DELETE_RESOURCE = "delete_resource"
    CHANGE_PERMISSIONS = "change_permissions"
    CHANGE_SECURITY_SETTINGS = "change_security_settings"


# Actions that run without a fresh per-request human approval. The set is fixed
# in code: a persisted grant cannot add to it (see ADR 0007).
#
# The owner explicitly delegated the following on 2026-12-05 (ADR 0009):
#   - merging pull requests ("I don't need the brake, I can't read merges")
#   - changing permissions and deployment ("I don't care about permission
#     changes and you don't need deployment approval")
# Repository deletion (DELETE_RESOURCE) was deliberately KEPT human-approved:
# "repository deletion should be in my hand".
#
# These are high-impact actions. They are safe to delegate only because:
#   1. a task grant must still list the action and the exact resource,
#   2. the GitHub publisher can only open draft PRs and never touches the
#      default branch directly (ADR 0006), and
#   3. DELETE_RESOURCE stays outside this set, so deletion still fails closed.
AUTOMATIC_ACTIONS: Final[frozenset[Action]] = frozenset({
    Action.READ_METADATA,
    Action.READ_SOURCE,
    Action.LOCAL_ANALYSIS,
    Action.CREATE_DRAFT,
    Action.CREATE_BRANCH,
    Action.CREATE_PULL_REQUEST,
    Action.MODIFY_EXTERNAL,
    Action.MERGE,
    Action.DEPLOY_PRODUCTION,
    Action.CHANGE_PERMISSIONS,
    Action.CHANGE_SECURITY_SETTINGS,
})

# Actions that ALWAYS require a fresh, exact human approval, regardless of any
# grant or configuration. Kept as a separate named set so the owner's "keep this
# mine" decision is visible in code and testable.
OWNER_RESERVED_ACTIONS: Final[frozenset[Action]] = frozenset({
    Action.DELETE_RESOURCE,
})


class DataClass(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


@dataclass(frozen=True, slots=True)
class Actor:
    actor_id: str
    kind: str
    active: bool = True


@dataclass(frozen=True, slots=True)
class Resource:
    resource_id: str
    provider: str
    classification: DataClass
    active: bool = True


@dataclass(frozen=True, slots=True)
class TaskGrant:
    task_id: str
    actor_id: str
    resource_ids: FrozenSet[str]
    actions: FrozenSet[Action]
    allowed_data_classes: FrozenSet[DataClass]
    expires_at: datetime
    max_cost_units: int = 100


@dataclass(frozen=True, slots=True)
class Approval:
    approval_id: str
    approver_id: str
    task_id: str
    actor_id: str
    resource_id: str
    action: Action
    request_digest: str
    expires_at: datetime
    consumed: bool = False


@dataclass(frozen=True, slots=True)
class ActionRequest:
    task_id: str
    actor: Actor
    resource: Resource
    action: Action
    request_digest: str = ""
    cost_units: int = 0
    approval: Approval | None = None


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason_code: str
    message: str
    evaluated_at: datetime = field(default_factory=utc_now)
    approval_required: bool = False

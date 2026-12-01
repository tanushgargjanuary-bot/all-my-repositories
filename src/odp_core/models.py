from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Final


def utc_now() -> datetime:
    return datetime.now(UTC)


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


class DataClass(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


#: Actions that may run on a task grant alone, without a fresh human approval.
#:
#: This set is defined in code on purpose. A grant *opts in* to a subset of these
#: actions; it can never add to them. Anything that can write grant data (an import,
#: a migration, a future API) must not be able to exempt ``merge``,
#: ``change_permissions`` or any other high-risk action from approval, so both the
#: in-memory policy engine and the durable authoriser read this one constant.
#: See docs/decisions/0007-code-defined-approval-exemptions.md.
AUTOMATIC_ACTIONS: Final[frozenset[Action]] = frozenset(
    {
        Action.READ_METADATA,
        Action.READ_SOURCE,
        Action.LOCAL_ANALYSIS,
        Action.CREATE_DRAFT,
    }
)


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
    resource_ids: frozenset[str]
    actions: frozenset[Action]
    allowed_data_classes: frozenset[DataClass]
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

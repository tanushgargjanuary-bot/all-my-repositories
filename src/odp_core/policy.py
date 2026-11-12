from datetime import UTC, datetime

from .models import Action, ActionRequest, Approval, DataClass, PolicyDecision, TaskGrant

AUTOMATIC_ACTIONS = frozenset(
    {
        Action.READ_METADATA,
        Action.READ_SOURCE,
        Action.LOCAL_ANALYSIS,
        Action.CREATE_DRAFT,
    }
)


class PolicyEngine:
    """Deterministic authorisation. No LLM or caller boolean can grant access."""

    def __init__(
        self,
        grants: dict[str, TaskGrant] | None = None,
        trusted_approvers: frozenset[str] = frozenset(),
    ):
        self._grants = dict(grants or {})
        self._trusted_approvers = trusted_approvers
        self._consumed_approvals: set[str] = set()

    @staticmethod
    def _deny(code: str, message: str, approval_required: bool = False) -> PolicyDecision:
        return PolicyDecision(False, code, message, approval_required=approval_required)

    def evaluate(self, request: ActionRequest, now: datetime | None = None) -> PolicyDecision:
        current = now or datetime.now(UTC)
        if current.tzinfo is None:
            return self._deny("invalid_clock", "Evaluation time must include a timezone.")
        actor = request.actor
        resource = request.resource
        if not actor.actor_id or not resource.resource_id or not request.task_id:
            return self._deny("invalid_identity", "Actor, resource and task IDs are required.")
        if not actor.active:
            return self._deny("actor_inactive", "Actor is inactive.")
        if not resource.active:
            return self._deny("resource_inactive", "Resource is inactive.")
        if resource.classification == DataClass.RESTRICTED:
            return self._deny(
                "restricted_data", "Restricted data is blocked from ordinary task access."
            )

        grant = self._grants.get(request.task_id)
        if grant is None:
            return self._deny("grant_missing", "No task grant exists.")
        if grant.expires_at.tzinfo is None or current >= grant.expires_at:
            return self._deny("grant_expired", "Task grant is expired or has an invalid expiry.")
        if grant.actor_id != actor.actor_id:
            return self._deny("actor_mismatch", "Task grant belongs to a different actor.")
        if resource.resource_id not in grant.resource_ids:
            return self._deny("resource_not_allowed", "Resource is outside the task allowlist.")
        if request.action not in grant.actions:
            return self._deny("action_not_allowed", "Action is outside the task allowlist.")
        if resource.classification not in grant.allowed_data_classes:
            return self._deny(
                "data_class_not_allowed", "Task is not allowed to process this data class."
            )
        if isinstance(request.cost_units, bool) or request.cost_units < 0:
            return self._deny("invalid_cost", "Cost units must be a non-negative integer.")
        if request.cost_units > grant.max_cost_units:
            return self._deny("cost_limit_exceeded", "Task cost limit exceeded.")

        if request.action in AUTOMATIC_ACTIONS:
            return PolicyDecision(True, "allowed", "Action is allowed by the task grant.")
        return self._check_approval(request, current)

    def _check_approval(self, request: ActionRequest, current: datetime) -> PolicyDecision:
        approval: Approval | None = request.approval
        if approval is None:
            return self._deny(
                "approval_required", "This action requires exact human approval.", True
            )
        if approval.approver_id not in self._trusted_approvers:
            return self._deny("approver_untrusted", "Approver is not trusted.", True)
        if approval.consumed or approval.approval_id in self._consumed_approvals:
            return self._deny("approval_replayed", "Approval has already been consumed.", True)
        if approval.expires_at.tzinfo is None or current >= approval.expires_at:
            return self._deny(
                "approval_expired", "Approval is expired or has an invalid expiry.", True
            )
        if (
            approval.task_id != request.task_id
            or approval.actor_id != request.actor.actor_id
            or approval.resource_id != request.resource.resource_id
            or approval.action != request.action
            or not approval.request_digest
            or approval.request_digest != request.request_digest
        ):
            return self._deny(
                "approval_mismatch", "Approval does not match this exact request.", True
            )
        self._consumed_approvals.add(approval.approval_id)
        return PolicyDecision(True, "approved", "Exact human approval accepted.")

    def require(self, request: ActionRequest, now: datetime | None = None) -> PolicyDecision:
        decision = self.evaluate(request, now)
        if not decision.allowed:
            from .errors import PolicyDenied

            raise PolicyDenied(f"{decision.reason_code}: {decision.message}")
        return decision

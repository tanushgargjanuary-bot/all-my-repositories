from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from .errors import PolicyDenied
from .models import ActionRequest, PolicyDecision
from .policy import PolicyEngine


@dataclass(frozen=True, slots=True)
class AuditEvent:
    actor_id: str
    task_id: str
    resource_id: str
    action: str
    allowed: bool
    reason_code: str
    occurred_at: datetime


class AuditSink(Protocol):
    def write(self, event: AuditEvent) -> None: ...


class InMemoryAuditSink:
    """Test/development sink. Not durable and not tamper-proof."""

    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def write(self, event: AuditEvent) -> None:
        self.events.append(event)


def record_decision(
    sink: AuditSink,
    actor_id: str,
    task_id: str,
    resource_id: str,
    action: str,
    decision: PolicyDecision,
) -> None:
    sink.write(
        AuditEvent(
            actor_id=actor_id,
            task_id=task_id,
            resource_id=resource_id,
            action=action,
            allowed=decision.allowed,
            reason_code=decision.reason_code,
            occurred_at=datetime.now(UTC),
        )
    )


class Authorizer:
    """Policy gate that records both approvals and denials before returning."""

    def __init__(self, policy_engine: PolicyEngine, audit_sink: AuditSink) -> None:
        self._policy_engine = policy_engine
        self._audit_sink = audit_sink

    def authorize(self, request: ActionRequest, now: datetime | None = None) -> PolicyDecision:
        decision = self._policy_engine.evaluate(request, now)
        record_decision(
            self._audit_sink,
            request.actor.actor_id,
            request.task_id,
            request.resource.resource_id,
            request.action.value,
            decision,
        )
        if not decision.allowed:
            raise PolicyDenied(f"{decision.reason_code}: {decision.message}")
        return decision

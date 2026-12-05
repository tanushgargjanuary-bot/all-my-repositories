"""Append-only audit event models and sink protocol for ODP."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from .models import PolicyDecision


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


def record_decision(sink: AuditSink, actor_id: str, task_id: str,
                    resource_id: str, action: str, decision: PolicyDecision) -> None:
    sink.write(AuditEvent(
        actor_id=actor_id,
        task_id=task_id,
        resource_id=resource_id,
        action=action,
        allowed=decision.allowed,
        reason_code=decision.reason_code,
        occurred_at=datetime.now(timezone.utc),
    ))


class Authorizer:
    """Policy gate that records both approvals and denials before returning."""

    def __init__(self, policy_engine, audit_sink: AuditSink) -> None:
        self._policy_engine = policy_engine
        self._audit_sink = audit_sink

    def authorize(self, request, now=None) -> PolicyDecision:
        decision = self._policy_engine.evaluate(request, now)
        record_decision(
            self._audit_sink, request.actor.actor_id, request.task_id,
            request.resource.resource_id, request.action.value, decision
        )
        if not decision.allowed:
            from .errors import PolicyDenied
            raise PolicyDenied(f"{decision.reason_code}: {decision.message}")
        return decision

"""Durable authorisation boundary for actions that require human approval."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .errors import PolicyDenied
from .security_store import SecurityStore, request_digest


class SecureAuthorizer:
    """Requires a host-authenticated actor identity and a durable task grant.

    Authentication is delegated to the trusted host. Passing an Actor object
    or arbitrary actor_id is not proof of identity. The host must derive this
    value from an authenticated session or workload identity.
    """

    def __init__(self, store: SecurityStore, trusted_approver_keys: dict[str, bytes]):
        self.store = store
        self.trusted_approver_keys = dict(trusted_approver_keys)

    def authorize(self, *, authenticated_actor_id: str, task_id: str,
                  resource_id: str, action: str, payload: Any, cost_units: int,
                  data_class: str = "internal",
                  approval: dict[str, str] | None = None,
                  now: datetime | None = None) -> str:
        current = now or datetime.now(timezone.utc)
        digest = ""
        try:
            if current.tzinfo is None or not authenticated_actor_id:
                raise PolicyDenied("authenticated identity and timezone-aware clock are required")
            grant_record = self.store.get_grant(task_id, current)
            if grant_record is None:
                raise PolicyDenied("grant_missing_or_expired")
            grant = grant_record["grant"]
            if grant_record["actor_id"] != authenticated_actor_id:
                raise PolicyDenied("actor_mismatch")
            if resource_id not in grant.get("resource_ids", []):
                raise PolicyDenied("resource_not_allowed")
            if action not in grant.get("actions", []):
                raise PolicyDenied("action_not_allowed")
            if data_class == "restricted" or data_class not in grant.get("allowed_data_classes", []):
                raise PolicyDenied("data_class_not_allowed")
            if isinstance(cost_units, bool) or not isinstance(cost_units, int):
                raise PolicyDenied("invalid_cost")
            if cost_units < 0 or cost_units > int(grant.get("max_cost_units", 0)):
                raise PolicyDenied("cost_limit_exceeded")
            digest = request_digest(task_id=task_id, actor_id=authenticated_actor_id,
                                    resource_id=resource_id, action=action,
                                    payload=payload, cost_units=cost_units)
            automatic = set(grant.get("automatic_actions", []))
            if action not in automatic:
                if not approval:
                    raise PolicyDenied("approval_required")
                ok = self.store.consume_approval(
                    approval_id=approval.get("approval_id", ""),
                    approver_id=approval.get("approver_id", ""),
                    task_id=task_id, actor_id=authenticated_actor_id,
                    resource_id=resource_id, action=action, digest=digest,
                    signature=approval.get("signature", ""),
                    trusted_keys=self.trusted_approver_keys, now=current)
                if not ok:
                    raise PolicyDenied("approval_invalid_expired_mismatched_or_replayed")
            self.store.append_audit({
                "actor_id": authenticated_actor_id, "task_id": task_id,
                "resource_id": resource_id, "action": action, "digest": digest,
                "data_class": data_class, "decision": "allow",
                "occurred_at": current.isoformat()
            })
            return digest
        except PolicyDenied as exc:
            # Fail closed: if the audit store is unavailable, do not return a
            # policy result that could be mistaken for a completed operation.
            self.store.append_audit({
                "actor_id": authenticated_actor_id or "unknown", "task_id": task_id or "unknown",
                "resource_id": resource_id or "unknown", "action": action or "unknown",
                "digest": digest, "data_class": data_class, "decision": "deny",
                "reason": str(exc), "occurred_at": current.isoformat()
            })
            raise

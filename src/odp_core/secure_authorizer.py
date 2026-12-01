"""Durable authorisation boundary for actions that require human approval.

Two rules keep this boundary honest:

* the *classification* of a resource is read from the security store, never from the
  caller, so a request cannot downgrade what it is touching;
* the set of actions that may proceed without approval is defined in code
  (``models.AUTOMATIC_ACTIONS``). A grant may opt in to a subset of that set, but it can
  never extend it, because grant rows are data and data must not be able to lift an
  approval requirement.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .errors import PolicyDenied
from .models import AUTOMATIC_ACTIONS
from .security_store import SecurityStore, request_digest


class SecureAuthorizer:
    """Uses host-authenticated identity and trusted resource classification."""

    def __init__(self, store: SecurityStore, trusted_approver_keys: dict[str, bytes]):
        self.store = store
        self.trusted_approver_keys = dict(trusted_approver_keys)

    def authorize(
        self,
        *,
        authenticated_actor_id: str,
        task_id: str,
        resource_id: str,
        action: str,
        payload: Any,
        cost_units: int,
        approval: dict[str, str] | None = None,
        now: datetime | None = None,
    ) -> str:
        current = now or datetime.now(UTC)
        digest = ""
        classification = "unknown"
        try:
            if current.tzinfo is None or current.utcoffset() is None or not authenticated_actor_id:
                raise PolicyDenied("authenticated identity and timezone-aware clock are required")
            grant_record = self.store.get_grant(task_id, current)
            if grant_record is None:
                raise PolicyDenied("grant_missing_or_expired")
            grant = grant_record["grant"]
            if grant_record["actor_id"] != authenticated_actor_id:
                raise PolicyDenied("actor_mismatch")
            if resource_id not in grant.get("resource_ids", []):
                raise PolicyDenied("resource_not_allowed")
            resource = self.store.get_resource(resource_id)
            if resource is None:
                raise PolicyDenied("resource_unknown")
            if not resource["active"]:
                raise PolicyDenied("resource_inactive")
            classification = resource["classification"]
            if classification == "restricted" or classification not in grant.get(
                "allowed_data_classes", []
            ):
                raise PolicyDenied("data_class_not_allowed")
            if action not in grant.get("actions", []):
                raise PolicyDenied("action_not_allowed")
            if isinstance(cost_units, bool) or not isinstance(cost_units, int):
                raise PolicyDenied("invalid_cost")
            if cost_units < 0 or cost_units > int(grant.get("max_cost_units", 0)):
                raise PolicyDenied("cost_limit_exceeded")
            digest = request_digest(
                task_id=task_id,
                actor_id=authenticated_actor_id,
                resource_id=resource_id,
                action=action,
                payload=payload,
                cost_units=cost_units,
            )
            # Intersect the grant's opt-in list with the code-defined safe set. An action
            # outside that set always needs approval, whatever the grant claims.
            automatic = {
                str(candidate)
                for candidate in grant.get("automatic_actions", [])
                if str(candidate) in AUTOMATIC_ACTIONS
            }
            if action not in automatic:
                if not approval:
                    raise PolicyDenied("approval_required")
                ok = self.store.consume_approval(
                    approval_id=approval.get("approval_id", ""),
                    approver_id=approval.get("approver_id", ""),
                    task_id=task_id,
                    actor_id=authenticated_actor_id,
                    resource_id=resource_id,
                    action=action,
                    digest=digest,
                    signature=approval.get("signature", ""),
                    trusted_keys=self.trusted_approver_keys,
                    now=current,
                )
                if not ok:
                    raise PolicyDenied("approval_invalid_expired_mismatched_or_replayed")
            self.store.append_audit(
                {
                    "actor_id": authenticated_actor_id,
                    "task_id": task_id,
                    "resource_id": resource_id,
                    "action": action,
                    "digest": digest,
                    "data_class": classification,
                    "decision": "allow",
                    "occurred_at": current.isoformat(),
                }
            )
        except PolicyDenied as exc:
            self.store.append_audit(
                {
                    "actor_id": authenticated_actor_id or "unknown",
                    "task_id": task_id or "unknown",
                    "resource_id": resource_id or "unknown",
                    "action": action or "unknown",
                    "digest": digest,
                    "data_class": classification,
                    "decision": "deny",
                    "reason": str(exc),
                    "occurred_at": current.isoformat(),
                }
            )
            raise
        return digest

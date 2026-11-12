"""Provider-neutral, fail-closed discovery contracts.

These contracts describe metadata observations. They do not grant permission to
read, modify, execute or synchronise the underlying resources.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

ALLOWED_CLASSIFICATIONS = frozenset({"public", "internal", "confidential", "restricted"})
ALLOWED_STATUSES = frozenset({"observed", "partial", "stale", "error"})
_PROVIDER_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_MAX_FIELD_LENGTH = 2048
_MAX_CANONICAL_URI_LENGTH = 4096
_MAX_METADATA_BYTES = 256_000
_MAX_WARNINGS = 100


def utc_iso(value: datetime) -> str:
    raw: object = value
    if not isinstance(raw, datetime) or raw.tzinfo is None or raw.utcoffset() is None:
        raise ValueError("observed_at must be a timezone-aware datetime")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _require_text(name: str, value: object, *, maximum: int = _MAX_FIELD_LENGTH) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    if len(value) > maximum:
        raise ValueError(f"{name} exceeds the {maximum} character limit")


def _canonical_metadata(value: object) -> tuple[dict[str, Any], str]:
    if not isinstance(value, dict):
        raise TypeError("metadata must be a JSON object")
    try:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        raw = encoded.encode("utf-8")
        if len(raw) > _MAX_METADATA_BYTES:
            raise ValueError("metadata exceeds the 256 KB limit")
        # Detach the observation from a caller-owned mutable input object.
        detached = copy.deepcopy(value)
        return detached, encoded
    except (TypeError, ValueError, RecursionError) as exc:
        if isinstance(exc, ValueError) and str(exc) == "metadata exceeds the 256 KB limit":
            raise
        raise ValueError("metadata must be finite, acyclic JSON-compatible data") from exc


@dataclass(frozen=True, slots=True)
class ResourceObservation:
    provider: str
    provider_resource_id: str
    resource_type: str
    display_name: str
    classification: str
    source_uri: str
    observed_at: datetime
    canonical_uri: str | None = None
    status: str = "observed"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_text("provider", self.provider, maximum=64)
        if not _PROVIDER_PATTERN.fullmatch(self.provider):
            raise ValueError("provider must be a lowercase provider slug")
        for name, value in (
            ("provider_resource_id", self.provider_resource_id),
            ("resource_type", self.resource_type),
            ("display_name", self.display_name),
            ("source_uri", self.source_uri),
        ):
            _require_text(name, value)
        raw_classification: object = self.classification
        if (
            not isinstance(raw_classification, str)
            or raw_classification not in ALLOWED_CLASSIFICATIONS
        ):
            raise ValueError("unsupported data classification")
        raw_status: object = self.status
        if not isinstance(raw_status, str) or raw_status not in ALLOWED_STATUSES:
            raise ValueError("unsupported observation status")
        utc_iso(self.observed_at)
        if self.canonical_uri is not None:
            _require_text("canonical_uri", self.canonical_uri, maximum=_MAX_CANONICAL_URI_LENGTH)
        detached, _ = _canonical_metadata(self.metadata)
        object.__setattr__(self, "metadata", detached)

    @property
    def payload_hash(self) -> str:
        payload = {
            "provider": self.provider,
            "provider_resource_id": self.provider_resource_id,
            "resource_type": self.resource_type,
            "display_name": self.display_name,
            "classification": self.classification,
            "source_uri": self.source_uri,
            "canonical_uri": self.canonical_uri,
            "status": self.status,
            "metadata": self.metadata,
        }
        raw = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class DiscoveryBatch:
    observations: tuple[ResourceObservation, ...]
    partial: bool = False
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.observations, tuple):
            raise TypeError("observations must be a tuple")
        if any(not isinstance(item, ResourceObservation) for item in self.observations):
            raise TypeError("every observation must be a ResourceObservation")
        if not isinstance(self.partial, bool):
            raise TypeError("partial must be a boolean")
        raw_warnings: object = self.warnings
        if not isinstance(raw_warnings, tuple) or len(raw_warnings) > _MAX_WARNINGS:
            raise ValueError("warnings must be a tuple with at most 100 entries")
        for warning in self.warnings:
            _require_text("warning", warning, maximum=1024)
        identities = [(item.provider, item.provider_resource_id) for item in self.observations]
        if len(identities) != len(set(identities)):
            raise ValueError("a discovery batch cannot contain duplicate provider resource IDs")
        if (
            self.partial
            and self.observations
            and any(item.status == "observed" for item in self.observations)
        ):
            raise ValueError(
                "observations in a partial batch must use partial, stale or error status"
            )
        if not self.partial and any(
            item.status in {"partial", "error"} for item in self.observations
        ):
            raise ValueError("partial or error observations require a partial batch")


@runtime_checkable
class DiscoveryAdapter(Protocol):
    """Minimum structural interface implemented by every trusted adapter."""

    provider: str

    def discover(self) -> DiscoveryBatch:
        """Return a bounded metadata batch without mutating provider state."""


def validate_adapter_batch(adapter: DiscoveryAdapter, batch: object) -> DiscoveryBatch:
    """Validate an adapter result at the integration boundary.

    Call this immediately after discover(), before registry persistence. It
    catches structurally valid but semantically inconsistent adapter output.
    """
    if not isinstance(adapter, DiscoveryAdapter):
        raise TypeError("adapter does not implement the DiscoveryAdapter protocol")
    provider: object = adapter.provider
    if not isinstance(provider, str) or not _PROVIDER_PATTERN.fullmatch(provider):
        raise ValueError("adapter provider must be a lowercase provider slug")
    if not isinstance(batch, DiscoveryBatch):
        raise TypeError("adapter discover() must return DiscoveryBatch")
    if any(item.provider != adapter.provider for item in batch.observations):
        raise ValueError("observation provider does not match adapter provider")
    return batch

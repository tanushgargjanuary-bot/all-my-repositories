"""Provider-neutral discovery contracts.

These contracts describe observed resources. They do not grant permission to
read, modify, execute or synchronise the underlying resources.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable


ALLOWED_CLASSIFICATIONS = frozenset({"public", "internal", "confidential", "restricted"})
ALLOWED_STATUSES = frozenset({"observed", "partial", "stale", "error"})


def utc_iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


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
        for name, value in (
            ("provider", self.provider),
            ("provider_resource_id", self.provider_resource_id),
            ("resource_type", self.resource_type),
            ("display_name", self.display_name),
            ("source_uri", self.source_uri),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
            if len(value) > 2048:
                raise ValueError(f"{name} is too long")
        if self.classification not in ALLOWED_CLASSIFICATIONS:
            raise ValueError("unsupported data classification")
        if self.status not in ALLOWED_STATUSES:
            raise ValueError("unsupported observation status")
        utc_iso(self.observed_at)
        if self.canonical_uri is not None and (
            not isinstance(self.canonical_uri, str) or len(self.canonical_uri) > 4096
        ):
            raise ValueError("canonical_uri is invalid")
        try:
            encoded = json.dumps(self.metadata, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("metadata must be finite JSON-compatible data") from exc
        if len(encoded.encode("utf-8")) > 256_000:
            raise ValueError("metadata exceeds the 256 KB limit")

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
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class DiscoveryBatch:
    observations: tuple[ResourceObservation, ...]
    partial: bool = False
    warnings: tuple[str, ...] = ()


@runtime_checkable
class DiscoveryAdapter(Protocol):
    provider: str

    def discover(self) -> DiscoveryBatch:
        """Return metadata observations only; do not mutate provider state."""

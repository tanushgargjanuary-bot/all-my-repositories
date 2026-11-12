"""Adapters from provider-specific discovery to shared contracts."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from .github_discovery import DiscoveryResult as GitHubResult
from .local_discovery import LocalFilesystemDiscovery
from .provider_contracts import DiscoveryBatch, ResourceObservation


class GitHubClient(Protocol):
    def discover(self) -> GitHubResult: ...


class GitHubDiscoveryAdapter:
    provider = "github"

    def __init__(self, client: GitHubClient) -> None:
        self.client = client
        self.pages_fetched = 0

    def discover(self) -> DiscoveryBatch:
        result: GitHubResult = self.client.discover()
        now = datetime.now(UTC)
        observations = []
        for item in result.repositories:
            full_name = item["full_name"]
            private = item["visibility"] == "private"
            observations.append(
                ResourceObservation(
                    provider="github",
                    provider_resource_id=item["provider_id"],
                    resource_type="repository",
                    display_name=full_name,
                    classification="confidential" if private else "public",
                    source_uri=item["html_url"],
                    canonical_uri=item["html_url"],
                    observed_at=now,
                    status="partial" if result.partial else "observed",
                    metadata={
                        "full_name": full_name,
                        "visibility": item["visibility"],
                        "default_branch": item.get("default_branch"),
                        "archived": item.get("archived", False),
                        "owner": item.get("owner"),
                        "description": item.get("description"),
                    },
                )
            )
        # Expose real page usage so scan history does not overstate coverage.
        self.pages_fetched = result.pages_fetched
        return DiscoveryBatch(tuple(observations), result.partial, result.warnings)


class LocalFilesystemDiscoveryAdapter:
    provider = "localfs"

    def __init__(self, root: str | Path, *, max_depth: int = 8, max_entries: int = 10_000):
        self.scanner = LocalFilesystemDiscovery(root, max_depth=max_depth, max_entries=max_entries)

    def discover(self) -> DiscoveryBatch:
        result = self.scanner.scan()
        root_hash = hashlib.sha256(str(Path(result.root)).encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        observations = []
        root_name = Path(result.root).name or "filesystem-root"
        observations.append(
            ResourceObservation(
                provider=self.provider,
                provider_resource_id=root_hash,
                resource_type="directory_root",
                display_name=root_name,
                classification="confidential",
                source_uri="localfs://" + root_hash,
                observed_at=now,
                status="partial" if result.partial else "observed",
                metadata={"entry_count": len(result.entries), "partial": result.partial},
            )
        )
        for entry in result.entries:
            native_id = root_hash + ":" + entry.relative_path
            observations.append(
                ResourceObservation(
                    provider=self.provider,
                    provider_resource_id=native_id,
                    resource_type=entry.kind,
                    display_name=entry.relative_path,
                    classification="confidential",
                    source_uri="localfs://" + root_hash + "/" + entry.relative_path,
                    observed_at=now,
                    status="partial" if result.partial else "observed",
                    metadata={
                        "size_bytes": entry.size_bytes,
                        "modified_at_ns": entry.modified_at_ns,
                    },
                )
            )
        return DiscoveryBatch(tuple(observations), result.partial, result.warnings)

"""report.py -- shared JSON report schema for all meta-tools.

Every tool writes a report with this structure:

{
    "schema_version": 1,
    "run_id": "<uuid4>",
    "tool": "security_remediator",
    "target": "/abs/path",
    "repo_rev": "<short git sha or 'unknown'>",
    "findings": [ {Finding} ],
    "applied": [ {AppliedChange} ],
    "skipped": [ {SkippedFinding} ],
    "summary": { "critical": n, "high": n, "medium": n, "low": n, "total": n },
    "timestamp": "ISO8601 UTC"
}

Exit codes: 0 clean / 1 findings / 2 error / 3 needs-human
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path



def make_fingerprint(*parts: object) -> str:
    """Stable dedupe fingerprint: SHA-256 of the colon-joined parts, truncated.

    Every meta-tool used to carry its own copy of this helper (with two
    flavours: file+name and file+line+pattern). The recipes were identical,
    so this one shared implementation produces exactly the same
    fingerprints across runs as the copies did.
    """
    raw = ":".join(str(p) for p in parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]

@dataclass
class Finding:
    """One detected issue."""

    file: str
    line: int
    column: int
    tool: str
    pattern: str
    severity: str  # critical | high | medium | low | info
    message: str
    suggestion: str
    fixable: bool
    confidence: float  # 0.0 to 1.0
    fingerprint: str  # stable hash for dedupe across runs
    verification: str = "deferred"  # deferred | verified | skipped
    review_required: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def make_fingerprint(cls, file: str, line: int, pattern: str) -> str:
        return make_fingerprint(file, line, pattern)


@dataclass
class AppliedChange:
    """One change applied during a fix run."""

    file: str
    pattern: str
    pre_hash: str
    post_hash: str
    confidence: float
    reason: str


@dataclass
class SkippedFinding:
    """A finding that was not fixed and why."""

    fingerprint: str
    pattern: str
    file: str
    line: int
    reason: str  # "review_required", "not_fixable", "below_threshold", "policy_blocked"


@dataclass
class Report:
    """Complete tool run report."""

    schema_version: int = 1
    run_id: str = ""
    tool: str = ""
    target: str = ""
    repo_rev: str = "unknown"
    findings: list[Finding] = field(default_factory=list)
    applied: list[AppliedChange] = field(default_factory=list)
    skipped: list[SkippedFinding] = field(default_factory=list)
    scanned_files: int = 0
    timestamp: str = ""

    def __post_init__(self):
        if not self.run_id:
            self.run_id = new_run_id()
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    @property
    def summary(self) -> dict:
        sev = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        for f in self.findings:
            sev[f.severity] = sev.get(f.severity, 0) + 1
        return {
            "critical": sev["critical"],
            "high": sev["high"],
            "medium": sev["medium"],
            "low": sev["low"],
            "info": sev["info"],
            "total": len(self.findings),
            "fixable": sum(1 for f in self.findings if f.fixable),
            "applied": len(self.applied),
            "skipped": len(self.skipped),
        }

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "tool": self.tool,
            "target": self.target,
            "repo_rev": self.repo_rev,
            "findings": [f.to_dict() for f in self.findings],
            "applied": [asdict(a) for a in self.applied],
            "skipped": [asdict(s) for s in self.skipped],
            "summary": self.summary,
            "timestamp": self.timestamp,
        }

    def write(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str | Path) -> "Report":
        with open(path, "r") as f:
            data = json.load(f)
        findings = [Finding(**fd) for fd in data.get("findings", [])]
        applied = [AppliedChange(**ac) for ac in data.get("applied", [])]
        skipped = [SkippedFinding(**sk) for sk in data.get("skipped", [])]
        return cls(
            schema_version=data.get("schema_version", 1),
            run_id=data.get("run_id", ""),
            tool=data.get("tool", ""),
            target=data.get("target", ""),
            repo_rev=data.get("repo_rev", "unknown"),
            findings=findings,
            applied=applied,
            skipped=skipped,
            scanned_files=data.get("scanned_files", 0),
            timestamp=data.get("timestamp", ""),
        )

    def one_line(self) -> str:
        s = self.summary
        return (
            f"{self.tool} {self.target} | {s['total']} findings | "
            f"{len(self.applied)} applied | {len(self.skipped)} skipped | "
            f"exit {self.exit_code()}"
        )

    def exit_code(self) -> int:
        if self.summary["critical"] > 0 and len(self.applied) == 0:
            return 3  # needs-human
        if len(self.findings) > 0:
            return 1  # findings remain
        return 0  # clean


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def short_git_rev(cwd: Path | None = None) -> str:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return "unknown"

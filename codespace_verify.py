#!/usr/bin/env python3
"""
codespace_verify.py -- One-command verification for Ultron in your Codespace.

Run this in your Codespace after Chromium + crates.io access are available:

    python3 codespace_verify.py

It checks:
  1. Rust toolchain (cargo, rustc)
  2. crates.io network access
  3. Chromium availability for CDP tests
  4. cargo test -p ultron-cdp -- --ignored
  5. cargo test -p ultron-cdp
  6. cargo test --workspace
  7. Cargo.lock consistency

Outputs:
  - .meta_tools/reports/codespace_verify.json  (machine-readable)
  - .meta_tools/reports/VERIFY_REPORT.md       (human-readable)

Exit codes:
  0  everything passed
  1  some tests/findings failed
  2  environment missing (Chromium, cargo, network)
  3  needs human review
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


@dataclass
class CheckResult:
    name: str
    status: str  # pass | fail | skip | error
    detail: str
    command: Optional[str] = None
    output: Optional[str] = None
    duration_ms: int = 0


@dataclass
class VerifyReport:
    repo: str
    run_id: str
    checks: list[CheckResult] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()

    @property
    def passed(self) -> int:
        return sum(1 for c in self.checks if c.status == "pass")

    @property
    def failed(self) -> int:
        return sum(1 for c in self.checks if c.status == "fail")

    @property
    def errored(self) -> int:
        return sum(1 for c in self.checks if c.status == "error")

    @property
    def skipped(self) -> int:
        return sum(1 for c in self.checks if c.status == "skip")

    def to_dict(self) -> dict:
        return {
            "repo": self.repo,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "checks": [
                {
                    "name": c.name,
                    "status": c.status,
                    "detail": c.detail,
                    "command": c.command,
                    "output": c.output,
                    "duration_ms": c.duration_ms,
                }
                for c in self.checks
            ],
            "summary": {
                "passed": self.passed,
                "failed": self.failed,
                "errored": self.errored,
                "skipped": self.skipped,
                "total": len(self.checks),
            },
        }

    def write_json(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    def write_md(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Ultron Codespace Verification Report",
            "",
            f"Repo: {self.repo}",
            f"Run ID: {self.run_id}",
            f"Created: {self.created_at}",
            "",
            "## Summary",
            f"- Passed: {self.passed}",
            f"- Failed: {self.failed}",
            f"- Errored: {self.errored}",
            f"- Skipped: {self.skipped}",
            f"- Total: {len(self.checks)}",
            "",
            "## Checks",
            "",
        ]
        for c in self.checks:
            icon = {"pass": "✅", "fail": "❌", "error": "⚠️", "skip": "⏭️"}.get(
                c.status, "?"
            )
            lines.append(f"### {icon} {c.name}")
            lines.append(f"- Status: {c.status}")
            lines.append(f"- Detail: {c.detail}")
            if c.command:
                lines.append(f"- Command: `{c.command}`")
            if c.output:
                lines.append(f"- Output:\n```\n{c.output[:2000]}\n```")
            lines.append("")
        p.write_text("\n".join(lines) + "\n")

    def exit_code(self) -> int:
        if self.errored > 0:
            return 2  # environment missing
        if self.failed > 0:
            return 1  # tests failed
        return 0


# ---------------------------------------------------------------------------
# Check runners
# ---------------------------------------------------------------------------

def _run(cmd: list[str], cwd: Path, timeout: int = 600) -> CheckResult:
    import time

    start = time.time()
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
        duration = int((time.time() - start) * 1000)
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return CheckResult(
            name=" ".join(cmd[:3]),
            status="pass" if proc.returncode == 0 else "fail",
            detail=f"exit {proc.returncode}",
            command=" ".join(cmd),
            output=output,
            duration_ms=duration,
        )
    except subprocess.TimeoutExpired:
        duration = int((time.time() - start) * 1000)
        return CheckResult(
            name=" ".join(cmd[:3]),
            status="error",
            detail="timed out",
            command=" ".join(cmd),
            output="command timed out",
            duration_ms=duration,
        )
    except FileNotFoundError:
        duration = int((time.time() - start) * 1000)
        return CheckResult(
            name=" ".join(cmd[:3]),
            status="error",
            detail="command not found",
            command=" ".join(cmd),
            output=f"not found: {cmd[0]}",
            duration_ms=duration,
        )


def check_cargo(cwd: Path) -> CheckResult:
    return _run(["cargo", "--version"], cwd)


def check_rustc(cwd: Path) -> CheckResult:
    return _run(["rustc", "--version"], cwd)


def check_cratesio(cwd: Path) -> CheckResult:
    """Test crates.io network access with a quick cargo search."""
    import time

    start = time.time()
    try:
        proc = subprocess.run(
            ["cargo", "search", "serde", "--limit", "1"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=30,
        )
        duration = int((time.time() - start) * 1000)
        if proc.returncode == 0 and "serde" in proc.stdout:
            return CheckResult(
                name="crates.io network",
                status="pass",
                detail="crates.io reachable",
                command="cargo search serde --limit 1",
                output=proc.stdout[:200],
                duration_ms=duration,
            )
        return CheckResult(
            name="crates.io network",
            status="fail",
            detail=f"crates.io unreachable (exit {proc.returncode})",
            command="cargo search serde --limit 1",
            output=proc.stderr[:500],
            duration_ms=duration,
        )
    except subprocess.TimeoutExpired:
        duration = int((time.time() - start) * 1000)
        return CheckResult(
            name="crates.io network",
            status="error",
            detail="timed out",
            command="cargo search serde --limit 1",
            output="timed out",
            duration_ms=duration,
        )
    except FileNotFoundError:
        # No cargo at all: this is the documented "environment missing"
        # path (exit 2 via report.exit_code()), not a crash. _run() already
        # handles this for the other checks; check_cratesio must too.
        duration = int((time.time() - start) * 1000)
        return CheckResult(
            name="crates.io network",
            status="error",
            detail="cargo not found",
            command="cargo search serde --limit 1",
            output="not found: cargo",
            duration_ms=duration,
        )


def check_chromium(cwd: Path) -> CheckResult:
    """Look for Chromium binary in common locations."""
    candidates = [
        Path("/usr/bin/chromium"),
        Path("/usr/bin/chromium-browser"),
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
        Path.home() / ".cache" / "chromium" / "chrome-linux" / "chrome",
        Path.home() / ".cache" / "chromium-browser" / "chrome",
        Path("/opt/chromium") / "chrome",
    ]
    for c in candidates:
        if c.exists():
            return CheckResult(
                name="Chromium binary",
                status="pass",
                detail=f"found at {c}",
                command=None,
                output=str(c),
            )
    # Check chromiumoxide expected location
    return CheckResult(
        name="Chromium binary",
        status="error",
        detail="no Chromium found in common locations",
        command=None,
        output="checked: /usr/bin/chromium, chromium-browser, google-chrome, google-chrome-stable, ~/.cache/chromium/, /opt/chromium/",
    )


def check_cargo_lock(cwd: Path) -> CheckResult:
    lock = cwd / "Cargo.lock"
    if not lock.exists():
        return CheckResult(
            name="Cargo.lock",
            status="error",
            detail="Cargo.lock missing",
            command=None,
            output="Cargo.lock not found at repo root",
        )
    # Quick TOML validity check
    try:
        import tomllib

        with open(lock, "rb") as f:
            data = tomllib.load(f)
        packages = data.get("package", [])
        return CheckResult(
            name="Cargo.lock",
            status="pass",
            detail=f"{len(packages)} packages, valid TOML",
            command=None,
            output=f"Cargo.lock has {len(packages)} package entries",
        )
    except Exception as exc:
        return CheckResult(
            name="Cargo.lock",
            status="fail",
            detail=f"invalid TOML: {exc}",
            command=None,
            output=str(exc),
        )


def check_cdp_test_ignored(cwd: Path) -> CheckResult:
    return _run(
        ["cargo", "test", "-p", "ultron-cdp", "--", "--ignored"], cwd, timeout=600
    )


def check_cdp_test(cwd: Path) -> CheckResult:
    return _run(["cargo", "test", "-p", "ultron-cdp"], cwd, timeout=600)


def check_workspace_test(cwd: Path) -> CheckResult:
    return _run(["cargo", "test", "--workspace"], cwd, timeout=600)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    repo = Path.cwd().resolve()
    run_id = os.environ.get("ULTRON_RUN_ID", "")
    if not run_id:
        import uuid

        run_id = uuid.uuid4().hex[:12]

    report = VerifyReport(repo=str(repo), run_id=run_id)

    print("=" * 60)
    print("Ultron Codespace Verification")
    print("=" * 60)

    checks = [
        ("Rust toolchain - cargo", check_cargo, repo),
        ("Rust toolchain - rustc", check_rustc, repo),
        ("crates.io network", check_cratesio, repo),
        ("Chromium binary", check_chromium, repo),
        ("Cargo.lock validity", check_cargo_lock, repo),
        ("cargo test -p ultron-cdp -- --ignored", check_cdp_test_ignored, repo),
        ("cargo test -p ultron-cdp", check_cdp_test, repo),
        ("cargo test --workspace", check_workspace_test, repo),
    ]

    for name, fn, cwd in checks:
        print(f"\n▶ {name} ...")
        result = fn(cwd)
        result.name = name
        report.checks.append(result)
        icon = {"pass": "✅", "fail": "❌", "error": "⚠️", "skip": "⏭️"}.get(
            result.status, "?"
        )
        print(f"  {icon} {result.status.upper()}: {result.detail}")
        if result.output and result.status in ("fail", "error"):
            for line in result.output.strip().splitlines()[-5:]:
                print(f"     {line[:200]}")

    # Write reports
    report.write_json(".meta_tools/reports/codespace_verify.json")
    report.write_md(".meta_tools/reports/VERIFY_REPORT.md")

    print("\n" + "=" * 60)
    print("VERIFICATION COMPLETE")
    print("=" * 60)
    print(f"  Passed:  {report.passed}")
    print(f"  Failed:  {report.failed}")
    print(f"  Errored: {report.errored}")
    print(f"  Skipped: {report.skipped}")
    print(f"  Total:   {len(report.checks)}")
    print()
    print("📄 JSON report:  .meta_tools/reports/codespace_verify.json")
    print("📄 Markdown:     .meta_tools/reports/VERIFY_REPORT.md")

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())

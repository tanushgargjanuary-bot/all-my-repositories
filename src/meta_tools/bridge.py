"""CLI orchestrator for the Asynchronous Commit-Bridge v2."""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WORKFLOW_MAP = {
    "fetch": "fetch-files.yml",
    "exec": "remote-exec.yml",
    "dispatch": "dispatch-bundle.yml",
}
DB_PATH = Path("registry/context.db")


def init_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runs (
            req_id TEXT PRIMARY KEY,
            action TEXT NOT NULL,
            target_repo TEXT NOT NULL,
            run_id INTEGER,
            conclusion TEXT,
            timestamp TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def build_trigger_cmd(
    action: str,
    repo: str,
    req_id: str,
    arg: str,
    test_cmd: str = "pytest",
) -> list[str]:
    wf_name = WORKFLOW_MAP[action]
    cmd = [
        "gh",
        "workflow",
        "run",
        wf_name,
        "--ref",
        "main",
        "-f",
        f"target_repo={repo}",
        "-f",
        f"request_id={req_id}",
    ]
    if action == "fetch":
        cmd.extend(["-f", f"file_paths={arg}"])
    elif action == "exec":
        cmd.extend(["-f", f"command={arg}"])
    elif action == "dispatch":
        cmd.extend(["-f", f"payload_dir={arg}", "-f", f"test_cmd={test_cmd}"])
    return cmd


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI to GH Actions Bridge")
    parser.add_argument("action", choices=["fetch", "exec", "dispatch"])
    parser.add_argument("--repo", required=True, help="Target repository name")
    parser.add_argument("--req-id", required=True, help="Unique request ID")
    parser.add_argument(
        "--arg",
        required=True,
        help="File paths (fetch), bash command (exec), or payload dir (dispatch)",
    )
    parser.add_argument(
        "--test-cmd",
        default="pytest",
        help="Test command for dispatch action (default: pytest)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Max seconds to wait for workflow completion (default: 600)",
    )
    args = parser.parse_args()

    conn = init_db()
    wf_name = WORKFLOW_MAP[args.action]
    trigger_cmd = build_trigger_cmd(
        args.action, args.repo, args.req_id, args.arg, args.test_cmd
    )

    print(f"Triggering {wf_name} for {args.repo} [{args.req_id}]...")
    run_cmd(trigger_cmd)
    time.sleep(3)

    runs_raw = run_cmd(
        [
            "gh",
            "api",
            f"repos/{{owner}}/{{repo}}/actions/workflows/{wf_name}/runs?per_page=5",
        ]
    )
    runs = json.loads(runs_raw).get("workflow_runs", [])
    if not runs:
        print("Error: Could not locate triggered workflow run.", file=sys.stderr)
        sys.exit(1)

    run_id = runs[0]["id"]
    print(f"Tracking Run ID: {run_id}")

    deadline = time.time() + args.timeout
    conclusion = "unknown"
    while time.time() < deadline:
        status_raw = run_cmd(
            ["gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}"]
        )
        run_info = json.loads(status_raw)
        if run_info["status"] == "completed":
            conclusion = run_info.get("conclusion", "unknown")
            break
        print(f"Status: {run_info['status']}... waiting 8s.")
        time.sleep(8)
    else:
        print(f"Timeout reached waiting for run {run_id}.", file=sys.stderr)
        sys.exit(1)

    conn.execute(
        """
        INSERT OR REPLACE INTO runs (req_id, action, target_repo, run_id, conclusion, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            args.req_id,
            args.action,
            args.repo,
            run_id,
            conclusion,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    conn.close()

    print(f"Run completed (conclusion: {conclusion}). Pulling latest registry...")
    run_cmd(["git", "pull", "--rebase", "origin", "main"])
    print(f"Done. Inspect registry/ for {args.req_id} output.")


if __name__ == "__main__":
    main()

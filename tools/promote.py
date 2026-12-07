#!/usr/bin/env python3
"""Decide whether a bot pull request may be merged, and record a receipt.

Used by the fleet workflows and by the owner locally. It makes no GitHub writes:
it reads a small JSON file with the pull request state and prints a decision, so
the workflow can merge only on ``PROMOTE`` and a new chat can see *why*.

Example ``state.json``::

    {"repository": "owner/tlauncher-guide", "number": 12, "is_draft": false,
     "is_open": true, "mergeable": true, "checks": "success",
     "base_revision_seen": "abc123", "base_revision_now": "abc123",
     "base_branch": "main"}

Usage::

    python tools/promote.py --policy registry/policy/merge.json \
        --state state.json --holder agent-a [--lease-db registry/fleet.sqlite3]

Exit code: 0 promote, 3 wait, 4 reject. Never merges anything itself.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from odp_core.fleet_ops import LeaseManager  # noqa: E402
from odp_core.promotion import (CheckState, Decision, MergePolicy,  # noqa: E402
                                PullRequestState, decide_promotion)

EXIT_CODES = {Decision.PROMOTE: 0, Decision.WAIT: 3, Decision.REJECT: 4}


def build_state(data: dict) -> PullRequestState:
    return PullRequestState(
        repository=str(data["repository"]),
        number=int(data["number"]),
        is_draft=bool(data["is_draft"]),
        is_open=bool(data["is_open"]),
        mergeable=None if data.get("mergeable") is None else bool(data["mergeable"]),
        checks=CheckState(str(data.get("checks", "none"))),
        base_revision_seen=str(data.get("base_revision_seen", "")),
        base_revision_now=str(data.get("base_revision_now", "")),
        base_branch=str(data.get("base_branch", "main")),
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Decide whether a PR may be merged")
    parser.add_argument("--policy", required=True, help="merge policy JSON file")
    parser.add_argument("--state", required=True, help="pull request state JSON file")
    parser.add_argument("--holder", default=None, help="agent/chat holding the lease")
    parser.add_argument("--lease-db", default=None, help="lease database (default: registry/fleet.sqlite3)")
    parser.add_argument("--receipt", default=None, help="write a JSON receipt here")
    args = parser.parse_args(argv)

    policy = MergePolicy.from_file(args.policy)
    state = build_state(json.loads(Path(args.state).read_text(encoding="utf-8")))

    lease_held = False
    if args.holder is not None:
        lease_db = Path(args.lease_db or ROOT / "registry" / "fleet.sqlite3")
        active = {l["resource_id"]: l["holder"] for l in LeaseManager(lease_db).list_active_leases()}
        lease_held = active.get(state.repository) == args.holder or active.get(
            state.repository.casefold()) == args.holder

    decision, reason = decide_promotion(
        state, policy, holder=args.holder, lease_held=lease_held,
    )
    result = {
        "repository": state.repository,
        "number": state.number,
        "decision": str(decision),
        "reason": reason,
        "lease_held": lease_held,
        "holder": args.holder,
        "policy": sorted(policy.allow),
    }
    print(json.dumps(result, indent=2))
    if args.receipt:
        Path(args.receipt).parent.mkdir(parents=True, exist_ok=True)
        Path(args.receipt).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return EXIT_CODES[decision]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

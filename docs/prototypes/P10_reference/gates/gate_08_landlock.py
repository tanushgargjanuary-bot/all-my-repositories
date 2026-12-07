"""Gate 8 — all worker subprocesses spawn inside Landlock; a worker writing outside its
allowlist gets EACCES (§5.1 gate 8).

NOT RUN. This reference implementation has no sandbox: it spawns a plain subprocess with no
Landlock ruleset and no seccomp filter. Any "PASS" here would be a test of nothing.

What replaces it in the real implementation:
  crates/ultron-supervisor/src/sandbox/landlock.rs applying a ruleset before exec,
  asserted by tests/phase1/gate_08.sh (TASKS/010) — which is itself blocked on a 6.7+ kernel.
Host constraint measured this session: Landlock ABI 2, so the network rights this gate's
siblings need do not exist here even if the crate were built.
"""


def run():
    return {
        "gate": "8",
        "name": "workers spawn inside Landlock",
        "result": "NOT RUN",
        "detail": "no sandbox in the reference impl (plain subprocess); "
                  "real impl = TASKS/010, needs kernel 6.7+ (this host: ABI 2)",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))

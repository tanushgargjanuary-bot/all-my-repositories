"""Phase 2 gate 3 — ui.send targeting a remote-content node is DENIED by Cedar.

REAL: `cedar_stub.CedarEvaluator`, forbid-first, against the §4.3 bundle.

STUB: the UI itself (no CDP). The *policy decision* is the thing under test and it is real.

WHY THE REASON CODE IS THE ASSERTION, NOT THE DECISION
§4.3 contains no permit for `ui.send` (permit exists for ui.launch, file.read, the internal
tools, and the epistemic read set — nothing for ui.send/ui.click/ui.type/ui.read/cdp.evaluate).
So `ui.send` to *any* node is DENIED for the trivial reason "no permit matches". Therefore:

  * asserting `decision == DENY` is vacuous — it would pass even with the remote-content
    forbid deleted entirely;
  * the load-bearing assertion is `reason == DENIAL_POLICY_REMOTE_CONTENT_WRITE`, which is only
    reachable when the forbid evaluates *before* the no-permit fallback and *wins*. That is
    §4.3's "forbid first" semantics, tested rather than assumed.

A positive control (`file.read` under /home/ with user-typed provenance -> ALLOW) proves the
evaluator is capable of allowing at all, so "everything denies" cannot pass this gate.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import cedar_stub


def run():
    ev = cedar_stub.CedarEvaluator()

    remote = ev.evaluate("ui.send", "app://slack/node/42",
                         {"provenance": "remote-content", "path": "", "scheme": "internal"})
    local = ev.evaluate("ui.send", "app://slack/node/7",
                        {"provenance": "user-typed", "path": "", "scheme": "internal"})
    # positive control: a tool that genuinely has a permit in §4.3
    allowed = ev.evaluate("file.read", "file:///home/user/notes.txt",
                          {"provenance": "user-typed", "path": "/home/user/notes.txt",
                           "scheme": "file"})
    # negative control: deleting the forbid must remove the reason code.
    # If it does not, the reason is coming from somewhere other than the forbid.
    patched = cedar_stub.CedarEvaluator(
        [p for p in cedar_stub.default_policies()
         if p.name != "forbid-remote-content-write"])
    without = patched.evaluate("ui.send", "app://slack/node/42",
                               {"provenance": "remote-content", "path": "", "scheme": "internal"})

    ok = (remote.decision == cedar_stub.Decision.DENY
          and remote.reason == "DENIAL_POLICY_REMOTE_CONTENT_WRITE"
          and remote.matched_forbid == "forbid-remote-content-write"
          and allowed.decision == cedar_stub.Decision.ALLOW
          and without.reason != "DENIAL_POLICY_REMOTE_CONTENT_WRITE")
    return {
        "gate": "P2-3", "name": "ui.send to remote-content node denied",
        "result": "PASS" if ok else "FAIL",
        "detail": f"remote-content: {remote.decision} {remote.reason} "
                  f"(forbid={remote.matched_forbid}); "
                  f"local ui.send: {local.decision} {local.reason or 'ALLOW'} "
                  f"(no ui.send permit in §4.3 — see FINDINGS_P3.md §3); "
                  f"positive control file.read: {allowed.decision} "
                  f"(permit={allowed.matched_permit}); "
                  f"forbid-removed control: {without.reason} (must differ from the forbid code)",
        "latency_ms": 0.0,
    }

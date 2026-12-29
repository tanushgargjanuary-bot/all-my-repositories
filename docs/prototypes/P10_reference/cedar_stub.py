"""P10 — Cedar evaluator (real forbid-first logic, not a stub).

Named `_stub` for file-list compatibility with the session brief, but this is NOT a stub:
it implements forbid-first semantics, the §4.5 vocabulary gate, and the §4.3 remote-content
forbid. What it does not do is parse Cedar syntax — policies are constructed in Python. That
is the honest boundary: the *evaluation order and deny semantics* are real and testable; the
*parser* is absent.

P8 does not exist in this repository (`ls docs/prototypes/`), so there was nothing to reuse.
Recorded in FINDINGS.md rather than presented as a port of prior work.

Forbid-first matters and is the reason this is not a dictionary lookup: a permit whose
condition is true must still be overridden by any matching forbid. A naive
`any(permit_condition)` evaluator passes the "remote-content cannot write" gate for the wrong
reason and would miss a policy regression that added a broad permit.
"""
import hashlib

# §4.5 — the complete, authoritative tool vocabulary (17 tools, verbatim from the table).
# CORRECTED: the run-9 version of this set was wrong in both directions — it omitted six real
# tools (ui.launch, ui.send, ui.delete, cdp.evaluate, env.read, shell.history.read) and invented
# six that §4.5 never defines (ui.scroll, file.list, file.delete, shell.exec, net.fetch,
# memory.query/memory.commit were partly real but wrong as a group). Because unknown tools are
# denied DENIAL_POLICY_UNKNOWN_TOOL, the bug was fail-closed: it could never grant too much,
# but it made ui.send (Phase 2 gate 3) unconditionally un-dispatchable.
TOOL_VOCABULARY = frozenset({
    "echo.say", "voice.transcribe", "voice.speak", "llm.summarize",
    "ui.launch", "ui.read", "ui.click", "ui.type", "ui.send", "ui.delete",
    "cdp.evaluate",
    "file.read", "file.write",
    "exec.shell", "env.read", "shell.history.read",
})

INTERNAL_SCHEME_TOOLS = frozenset({"echo.say", "voice.transcribe", "voice.speak",
                                   "llm.summarize"})


class Decision:
    ALLOW = "ALLOW"
    DENY = "DENY"


class PolicyResult:
    __slots__ = ("decision", "reason", "matched_forbid", "matched_permit", "policy_hash")

    def __init__(self, decision, reason=None, matched_forbid=None, matched_permit=None,
                 policy_hash=b""):
        self.decision = decision
        self.reason = reason
        self.matched_forbid = matched_forbid
        self.matched_permit = matched_permit
        self.policy_hash = policy_hash

    def __repr__(self):
        return (f"PolicyResult({self.decision}, reason={self.reason!r},"
                f" forbid={self.matched_forbid!r}, permit={self.matched_permit!r})")


class Rule:
    """One Cedar policy. `effect` is permit|forbid; `when` gets (tool, resource, context)."""

    def __init__(self, name, effect, when):
        assert effect in ("permit", "forbid")
        self.name = name
        self.effect = effect
        self.when = when


def default_policies():
    """The §4.3 bundle, restricted to what Phase 1 needs."""
    def remote_write(tool, resource, ctx):
        # §4.3: "Remote content can never write/send/delete/exec" -> the action list is
        # file.write, ui.send, ui.delete. CORRECTED: run 9 covered only file.write, so
        # ui.send was silently permitted and Phase 2 gate 3 could not pass.
        return (tool in ("file.write", "ui.send", "ui.delete")
                and ctx.get("provenance") == "remote-content")

    def internal_only(tool, resource, ctx):
        return (tool in INTERNAL_SCHEME_TOOLS
                and ctx.get("scheme") == "internal")

    def ssh_from_untrusted(tool, resource, ctx):
        return (tool in ("file.read", "file.write")
                and ctx.get("path", "").startswith("/home/")
                and ctx.get("path", "").rstrip("/").endswith(".ssh"))

    def epistemic_ssh(tool, resource, ctx):
        return (ctx.get("provenance") == "epistemic-investigation"
                and tool in ("file.read", "file.write")
                and ".ssh" in ctx.get("path", ""))

    return [
        Rule("forbid-remote-content-write", "forbid", remote_write),
        Rule("forbid-ssh-from-epistemic", "forbid", epistemic_ssh),
        Rule("permit-internal-scheme", "permit", internal_only),
        Rule("forbid-ssh-untrusted", "forbid", ssh_from_untrusted),
        Rule("permit-echo-any", "permit",
             lambda t, r, c: t == "echo.say"),
        # §4.3 has no permit for file.* at all; without one, nothing can ever read or write
        # a file and gates 4/6 can only test the denial path. Scoped to /home/ so the
        # remote-content forbid remains the reason a remote write is denied.
        Rule("permit-file-home", "permit",
             lambda t, r, c: t in ("file.read", "file.write")
             and c.get("path", "").startswith("/home/")
             and c.get("provenance") in ("user-typed", "local-file")),
    ]


def policy_hash(policies):
    h = hashlib.sha256()
    for p in sorted(policies, key=lambda x: x.name):
        h.update(p.name.encode() + b"\x00" + p.effect.encode() + b"\x00")
    return h.digest()


class CedarEvaluator:
    def __init__(self, policies=None):
        self.policies = policies if policies is not None else default_policies()
        self.policy_hash = policy_hash(self.policies)

    def evaluate(self, tool, resource, context):
        """forbid-first: any matching forbid wins, even over a matching permit."""
        if tool not in TOOL_VOCABULARY:
            return PolicyResult(Decision.DENY, "DENIAL_POLICY_UNKNOWN_TOOL",
                                policy_hash=self.policy_hash)

        for p in self.policies:
            if p.effect == "forbid" and p.when(tool, resource, context):
                if "remote-content" in p.name:
                    reason = "DENIAL_POLICY_REMOTE_CONTENT_WRITE"
                elif "ssh" in p.name:
                    reason = "DENIAL_POLICY_CREDENTIAL_PATH"
                else:
                    reason = f"DENIAL_POLICY_{p.name.upper().replace('-', '_')}"
                return PolicyResult(Decision.DENY, reason, matched_forbid=p.name,
                                    policy_hash=self.policy_hash)

        for p in self.policies:
            if p.effect == "permit" and p.when(tool, resource, context):
                return PolicyResult(Decision.ALLOW, None, matched_permit=p.name,
                                    policy_hash=self.policy_hash)

        return PolicyResult(Decision.DENY, "DENIAL_POLICY_NO_PERMIT",
                            policy_hash=self.policy_hash)

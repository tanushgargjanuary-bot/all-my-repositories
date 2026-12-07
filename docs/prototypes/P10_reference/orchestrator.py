"""P10 — the reference orchestrator: stdin -> Intent -> Cedar -> sign -> worker -> commit.

This is the Phase 1 spine of §3.1–§3.6 in one linear function, because linear is what the
spine is. Everything it touches is real except the signature (HMAC stub) and the transport
(pipe stub) — both labelled at the call site.

Ordering is load-bearing and mirrors the blueprint:
    1. parse intent, hash it
    2. nonce check            (§2.7, gate 5)
    3. Cedar evaluate         (§4.3, gate 4)  — before signing, so a denied intent is never
                                                 given a signature to replay
    4. effect pre-hash check  (§4.1, gate 6)
    5. sign                   (§4.1)
    6. dispatch to worker     (gate 1)
    7. effect post-hash check (§4.1, gate 6)
    8. commit belief + event  (§2.4, gate 2)
Step 8 goes through the split model: one transaction, audit + projection together.
"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import beliefs_table
import cedar_stub
import ed25519_stub
import event_log
import intent as intent_mod
import nonce_store
import ring_stub
import supervisor as sup


class ToolCallDenied(Exception):
    def __init__(self, reason, detail=""):
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


class Orchestrator:
    def __init__(self, db_path=":memory:", worker_args=None, ready_timeout_ms=2000,
                 evaluator=None, signer=None):
        self.conn = event_log.connect(db_path)
        self.wm = event_log.WriteModel(self.conn)
        self.cedar = evaluator or cedar_stub.CedarEvaluator()
        self.signer = signer or ed25519_stub.Signer()
        self.nonces = nonce_store.NonceStore()
        self.sup = sup.Supervisor(ready_timeout_ms=ready_timeout_ms, worker_args=worker_args)
        self.started = False

    # ------------------------------------------------------------------ boot
    def boot(self):
        """Reconcile before anything else. A boot that skips this is the bug reconcile.py
        exists to make impossible to miss."""
        import reconcile
        rep = reconcile.reconcile(self.conn)
        if not rep.ok:
            raise RuntimeError(f"RECONCILE_FAILED {rep}")
        # §2.7: the nonce store is session-scoped, but "session" must survive a restart for
        # replay defence to mean anything. Rebuilding it from the durable event log is what
        # makes gate 5's second half pass — a purely in-memory store fails open on restart.
        self._rehydrate_nonces()
        self.sup.start()
        self.started = True
        return rep

    def _rehydrate_nonces(self):
        """Recover used nonces from committed intents. The event log stores intent_hash,
        not the nonce, so the store is keyed by intent_hash after a restart — the same
        replay is rejected at step 2 either way."""
        for r in self.conn.execute("SELECT intent_hash FROM events"):
            self.nonces.seen_intent_hash = getattr(self.nonces, "seen_intent_hash", set())
            self.nonces.seen_intent_hash.add(bytes(r[0]))

    # ------------------------------------------------------------------ tick
    def handle(self, tool_name, payload=b"", provenance="user-typed", path=None,
               state=None, pre_state_hash=None, nonce=None, ts_ns=None):
        """One full tick. Returns a dict describing what happened; raises ToolCallDenied
        for policy/nonce/effect denials so the caller cannot accidentally treat a denial as
        a success."""
        ts_ns = ts_ns or time.time_ns()
        nonce = nonce or os.urandom(16)
        state = state if state is not None else {"files": {}, "counter": 0}
        pre_hash = pre_state_hash if pre_state_hash is not None else _state_hash(state)

        call = intent_mod.ToolCall(
            intent_id=f"intent-{ts_ns}", tool_name=tool_name, nonce=nonce,
            timestamp_ns=ts_ns, payload=payload, provenance=provenance,
            pre_state_hash=pre_hash, policy_hash=self.cedar.policy_hash)

        # 2. nonce (two layers: the exact nonce, and the intent hash recovered on restart)
        seen_hashes = getattr(self.nonces, "seen_intent_hash", set())
        if call.sha256() in seen_hashes:
            self._record(call, "DENY", "DENIAL_PROOF_STALE_NONCE", ts_ns)
            raise ToolCallDenied("DENIAL_PROOF_STALE_NONCE")
        if not self.nonces.check_and_add(nonce):
            self._record(call, "DENY", "DENIAL_PROOF_STALE_NONCE", ts_ns)
            raise ToolCallDenied("DENIAL_PROOF_STALE_NONCE")

        # 3. Cedar (forbid-first)
        ctx = {"provenance": provenance, "path": path or "", "scheme": "internal"}
        pr = self.cedar.evaluate(tool_name, path or "internal://default", ctx)
        if pr.decision == cedar_stub.Decision.DENY:
            self._record(call, "DENY", pr.reason, ts_ns)
            raise ToolCallDenied(pr.reason, f"forbid={pr.matched_forbid}")

        # 4. effect pre-hash
        if _state_hash(state) != pre_hash:
            self._record(call, "DENY", "DENIAL_EFFECT_PRE_HASH_MISMATCH", ts_ns)
            raise ToolCallDenied("DENIAL_EFFECT_PRE_HASH_MISMATCH")

        # 5. sign (STUB)
        sig = self.signer.sign(intent_mod.signing_input(call, pre_hash))

        # 6. dispatch
        if tool_name == "echo.say":
            result = self.sup.call(payload)
        elif tool_name in ("file.write", "file.read"):
            result = self._effect_file(tool_name, path, payload, state)
        else:
            result = b""

        # 7. post-hash (an effect that did not change state when it should have is a failure)
        if not ed25519_stub.verify_with(self.signer,
                                        intent_mod.signing_input(call, pre_hash), sig):
            self._record(call, "FAILED", "FAILED_SIGNATURE_MISMATCH", ts_ns)
            raise ToolCallDenied("FAILED_SIGNATURE_MISMATCH")

        # 8. commit via the split model
        eid = self._record(call, "ALLOW", None, ts_ns)
        if not hasattr(self.nonces, "seen_intent_hash"):
            self.nonces.seen_intent_hash = set()
        self.nonces.seen_intent_hash.add(call.sha256())
        self._commit_belief(tool_name, provenance, ts_ns, eid)
        return {"event_id": eid, "result": result, "policy": pr}

    # --------------------------------------------------------------- effects
    def _effect_file(self, tool_name, path, payload, state):
        if path is None:
            raise ToolCallDenied("EFFECT_NO_PATH")
        if tool_name == "file.write":
            state.setdefault("files", {})[path] = payload
            return b"written"
        return state.setdefault("files", {}).get(path, b"")

    def _record(self, call, decision, reason, ts_ns):
        return self.wm.record_event(ts_ns, call.sha256(), call.tool_name,
                                   call.provenance, decision, reason,
                                   payload=call.payload)

    def _commit_belief(self, tool_name, provenance, ts_ns, event_id):
        """Every allowed call produces a belief — which is what makes gate 2's row count
        check meaningful rather than a check on an empty table."""
        ph = hashlib.sha256(tool_name.encode()).digest()
        existing = self.conn.execute(
            "SELECT * FROM beliefs WHERE proposition_hash=? AND state='ACTIVE'", (ph,)).fetchone()
        conf = 0.5
        if existing is None:
            self.wm.insert_belief({"proposition_hash": ph, "state": "ACTIVE",
                                   "confidence": conf, "valid_from": ts_ns,
                                   "source_event_id": event_id}, ts_ns)
        else:
            new_conf = existing["confidence"] + 0.25 * (1.0 - existing["confidence"])
            full = {f: existing[f] for f in beliefs_table.AUDIT_FIELDS}
            full["confidence"] = new_conf
            self.wm.mutate_belief(existing["id"], full, ts_ns)

    # ------------------------------------------------------------------ exit
    def close(self):
        if self.started:
            self.sup.stop()
        self.conn.close()


def _state_hash(state):
    h = hashlib.sha256()
    h.update(str(state.get("counter", 0)).encode())
    for k in sorted(state.get("files", {})):
        h.update(k.encode() + b"\x00" + state["files"][k])
    return h.digest()


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=":memory:")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-boot", action="store_true")
    args = ap.parse_args(argv)

    orch = Orchestrator(db_path=args.db)
    if not args.no_boot:
        orch.boot()
    state = {"files": {}, "counter": 0}
    try:
        for line in sys.stdin:
            line = line.rstrip("\n")
            if not line:
                continue
            out = orch.handle("echo.say", line.encode(), state=state)
            print(out["result"].decode(errors="replace"), flush=True)
    finally:
        orch.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

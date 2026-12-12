"""P10 — the echo worker (a real subprocess).

    STUB (transport only): the frames travel over a pipe, not the §2.2 shared-memory ring.
    REAL: process separation, the READY handshake, the heartbeat, and the exit codes the
    supervisor gates assert on.

Protocol on the control fds:
    worker -> parent   FRAME_READY        once, after the pipe is wired
    worker -> parent   FRAME_HEARTBEAT    every heartbeat_interval
    parent -> worker   FRAME_TOOL_CALL    echo payload
    worker -> parent   FRAME_TOOL_RESULT  echoed payload

Deliberate behaviours the gates depend on:
  * `--no-ready`   never sends READY (gate: ready-timeout, no zombie)
  * `--hang`       blocks without heartbeating (gate: heartbeat timeout + reap)
  * `--busy`       burns memory slowly (gate: OOM guard)
  * `--die-after N` exits after N calls (gate: restart accounting)
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ring_stub


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--read-fd", type=int, required=True)
    ap.add_argument("--write-fd", type=int, required=True)
    ap.add_argument("--heartbeat-ms", type=int, default=200)
    ap.add_argument("--no-ready", action="store_true")
    ap.add_argument("--hang", action="store_true")
    ap.add_argument("--busy", action="store_true")
    ap.add_argument("--die-after", type=int, default=-1)
    args = ap.parse_args()

    out = args.write_fd
    inp = args.read_fd

    if args.busy:
        blobs = []
        while True:
            blobs.append(bytearray(1 << 20))       # 1 MiB per tick
            time.sleep(0.02)

    if not args.no_ready:
        ring_stub.write_frame(out, ring_stub.FRAME_READY, b"echo-worker")

    if args.hang:
        # Blocked in a syscall-like wait with no heartbeat: the supervisor must notice.
        while True:
            time.sleep(3600)

    calls = 0
    last_hb = time.monotonic()
    while True:
        ftype, payload = ring_stub.read_frame(inp)
        if ftype is None:
            return 0                                # parent closed: clean exit
        if ftype == ring_stub.FRAME_TOOL_CALL:
            calls += 1
            ring_stub.write_frame(out, ring_stub.FRAME_TOOL_RESULT, b"echo:" + payload)
            if args.die_after >= 0 and calls >= args.die_after:
                os._exit(9)                          # abrupt, so the supervisor must reap
        now = time.monotonic()
        if (now - last_hb) * 1000.0 >= args.heartbeat_ms:
            ring_stub.write_frame(out, ring_stub.FRAME_HEARTBEAT, b"")
            last_hb = now


if __name__ == "__main__":
    sys.exit(main())

"""P10 — IPC between orchestrator and worker.

    STUB — INTERFACE ONLY. NOT SHARED MEMORY, NOT ZERO-COPY.

A `multiprocessing.Pipe` (or a plain os.pipe) carries length-prefixed frames. This gives the
orchestration real process separation, real blocking reads and real restart semantics — the
things the supervisor gates test. It does not give the ring's performance or its SPSC
invariants, and nothing here measures throughput.

The frame format is the §2.2 one (`[u32 len][u32 type][payload]`), so the code that reads it
is the code a real ring reader would be.
"""
import os
import struct

STUB = True
LABEL = "STUB — interface only, not shared memory"

FRAME_READY = 0x01
FRAME_HEARTBEAT = 0x02
FRAME_TOOL_CALL = 0x03
FRAME_TOOL_RESULT = 0x04


def encode(ftype, payload=b"", length=None):
    """[u32 total_len][u32 type][payload]; total_len covers type+payload."""
    body = struct.pack(">I", ftype) + payload
    return struct.pack(">I", length if length is not None else len(body)) + body


def decode(buf):
    if len(buf) < 4:
        return None, None
    (n,) = struct.unpack(">I", buf[:4])
    if len(buf) < 4 + n:
        return None, None
    body = buf[4:4 + n]
    (ftype,) = struct.unpack(">I", body[:4])
    return ftype, body[4:]


def read_frame(fd, timeout=None):
    """Blocking read of one whole frame. Returns (type, payload) or (None, None) at EOF."""
    head = _read_exact(fd, 4)
    if head is None:
        return None, None
    (n,) = struct.unpack(">I", head)
    body = _read_exact(fd, n)
    if body is None:
        return None, None
    (ftype,) = struct.unpack(">I", body[:4])
    return ftype, body[4:]


def write_frame(fd, ftype, payload=b""):
    data = encode(ftype, payload)
    while data:
        k = os.write(fd, data)
        data = data[k:]


def _read_exact(fd, n):
    chunks = []
    while n:
        b = os.read(fd, n)
        if not b:
            return None
        chunks.append(b)
        n -= len(b)
    return b"".join(chunks)

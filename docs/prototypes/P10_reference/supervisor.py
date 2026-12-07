"""P10 — supervisor: spawn, ready-timeout, restart policy, heartbeat, reap.

REAL here: process lifecycle, ready handshake, restart strategies, heartbeat timeout,
reaping (the thing gate 15's sibling gates 7 and 9 actually test). STUB: the transport is a
pipe (see ring_stub.py) and there is no seccomp or Landlock — so nothing in this file says
anything about sandboxing.

The reaping discipline is the part worth copying into the Rust implementation: every child is
waited on exactly once, by the supervisor that spawned it, and `poll()` is called before any
`kill()` so a child that already exited is not signalled. A `kill` on a reaped pid would hit
a recycled pid on a busy machine.
"""
import errno
import os
import select
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ring_stub

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "worker_echo.py")


class WorkerFailure(Exception):
    def __init__(self, reason, detail=""):
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


class Supervisor:
    def __init__(self, ready_timeout_ms=2000, heartbeat_timeout_ms=1500,
                 restart="one_for_one", max_restarts=3, window_s=10.0,
                 worker_args=None, python=None):
        self.ready_timeout_ms = ready_timeout_ms
        self.heartbeat_timeout_ms = heartbeat_timeout_ms
        self.restart = restart
        self.max_restarts = max_restarts
        self.window_s = window_s
        self.worker_args = worker_args or []
        self.python = python or sys.executable
        self.proc = None
        self.read_fd = None
        self.write_fd = None
        self.restarts = []            # monotonic timestamps
        self.generation = 0

    # ------------------------------------------------------------------ spawn
    def start(self):
        """Spawn the worker and wait for READY. Raises WorkerFailure on timeout, having
        reaped the child — a ready-timeout must never leave a zombie behind."""
        to_worker_r, to_worker_w = os.pipe()
        from_worker_r, from_worker_w = os.pipe()
        self.proc = subprocess.Popen(
            [self.python, WORKER, "--read-fd", str(to_worker_r),
             "--write-fd", str(from_worker_w)] + self.worker_args,
            pass_fds=(to_worker_r, from_worker_w),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, close_fds=True)
        os.close(to_worker_r)
        os.close(from_worker_w)
        self.read_fd, self.write_fd = from_worker_r, to_worker_w
        self.generation += 1

        deadline = time.monotonic() + self.ready_timeout_ms / 1000.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._kill_and_reap("ready-timeout")
                raise WorkerFailure("E_READY_TIMEOUT",
                                    f"no READY within {self.ready_timeout_ms} ms")
            r, _, _ = select.select([self.read_fd], [], [], remaining)
            if not r:
                continue
            ftype, payload = ring_stub.read_frame(self.read_fd)
            if ftype is None:
                st = self._reap()
                raise WorkerFailure("E_WORKER_EXITED_BEFORE_READY",
                                    f"exit status {st}")
            if ftype == ring_stub.FRAME_READY:
                return self.proc.pid

    # -------------------------------------------------------------- lifecycle
    def _kill_and_reap(self, why, sig=signal.SIGKILL):
        if self.proc is None:
            return None
        rc = self.proc.poll()
        if rc is None:
            try:
                os.kill(self.proc.pid, sig)
            except ProcessLookupError:
                pass
            rc = self.proc.wait(timeout=5)
        self._close_fds()
        return rc

    def _reap(self):
        if self.proc is None:
            return None
        rc = self.proc.wait(timeout=5)
        self._close_fds()
        return rc

    def _close_fds(self):
        for fd in (self.read_fd, self.write_fd):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self.read_fd = self.write_fd = None

    def zombie_count(self):
        """Children of this process currently in state Z. Reads /proc, not a book-keeping
        counter, so it cannot agree with a bug in the supervisor's own accounting."""
        n = 0
        me = os.getpid()
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                with open(f"/proc/{entry}/stat") as f:
                    fields = f.read().split()
                if len(fields) > 3 and int(fields[3]) == me and fields[2] == "Z":
                    n += 1
            except (FileNotFoundError, ProcessLookupError, IndexError):
                continue
        return n

    # ------------------------------------------------------------------ calls
    def call(self, payload, timeout_ms=3000):
        """Send one tool call; return the echoed payload or raise WorkerFailure."""
        ring_stub.write_frame(self.write_fd, ring_stub.FRAME_TOOL_CALL, payload)
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WorkerFailure("E_CALL_TIMEOUT", f"{timeout_ms} ms")
            r, _, _ = select.select([self.read_fd], [], [], remaining)
            if not r:
                continue
            ftype, data = ring_stub.read_frame(self.read_fd)
            if ftype is None:
                raise WorkerFailure("E_WORKER_DIED", "EOF on result pipe")
            if ftype == ring_stub.FRAME_TOOL_RESULT:
                return data
            # heartbeats are drained, not errors

    # --------------------------------------------------------------- restart
    def _restart_allowed(self):
        now = time.monotonic()
        self.restarts = [t for t in self.restarts if now - t < self.window_s]
        return len(self.restarts) < self.max_restarts

    def restart_after_failure(self):
        """One restart attempt under the window policy. Returns the new pid, or raises
        WorkerFailure("E_RESTART_BUDGET_EXHAUSTED") rather than looping."""
        if not self._restart_allowed():
            raise WorkerFailure("E_RESTART_BUDGET_EXHAUSTED",
                                f"{len(self.restarts)} restarts in {self.window_s}s")
        self.restarts.append(time.monotonic())
        self._kill_and_reap("restart")
        return self.start()

    def wait_heartbeat(self, timeout_ms=None):
        """Block until a heartbeat arrives; raise on silence. Gates 7 and 9 use this."""
        limit = (timeout_ms if timeout_ms is not None else self.heartbeat_timeout_ms)
        deadline = time.monotonic() + limit / 1000.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WorkerFailure("E_HEARTBEAT_TIMEOUT", f"{limit} ms of silence")
            r, _, _ = select.select([self.read_fd], [], [], remaining)
            if not r:
                continue
            ftype, _ = ring_stub.read_frame(self.read_fd)
            if ftype is None:
                raise WorkerFailure("E_WORKER_EXITED", "EOF while waiting for heartbeat")
            if ftype == ring_stub.FRAME_HEARTBEAT:
                return True

    def stop(self):
        """Terminate cleanly: close the pipe (worker exits on EOF), then reap."""
        if self.write_fd is not None:
            try:
                os.close(self.write_fd)
            except OSError:
                pass
            self.write_fd = None
        try:
            return self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            return self._kill_and_reap("stop")


class SupervisionError(Exception):
    pass

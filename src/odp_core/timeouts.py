"""Deadline and cancellation helpers for cooperative adapter execution.

The orchestration layer already carries a task ``deadline`` and a cooperative
``cancellation`` event, but nothing stopped a slow adapter from blocking the
calling thread past the deadline. The existing code only *checked* the clock
before and after ``adapter.execute``; a hung network call could still pin the
worker forever.

This module provides :func:`run_with_deadline`, which executes a callable on a
daemon thread and gives control back at the deadline. Two honest caveats are
recorded in the docstring and in ADR 0008:

* Python cannot forcibly kill a thread. On timeout the daemon thread may keep
  running until its own I/O times out. The *caller* is freed and the action is
  marked reconciliation-required; the adapter must still supply its own socket
  timeouts.
* This is not process isolation. A hostile adapter can still share memory with
  the host. Hard isolation requires a separate process or sandbox, which is a
  documented, deferred capability.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class DeadlineExceeded(TimeoutError):
    """Raised when a callable does not finish before its deadline."""


def run_with_deadline(fn: Callable[[], T], *, timeout_seconds: float,
                      cancellation: threading.Event | None = None) -> T:
    """Run ``fn`` and return its result, or raise on timeout/cancellation.

    ``timeout_seconds`` must be a positive, finite number. The callable runs on a
    daemon thread so a stuck adapter cannot keep the process alive at exit.
    """
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise TypeError("timeout_seconds must be a number")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if cancellation is not None and not isinstance(cancellation, threading.Event):
        raise TypeError("cancellation must be a threading.Event")

    box: dict[str, Any] = {}

    def _target() -> None:
        try:
            box["result"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
            box["error"] = exc

    worker = threading.Thread(target=_target, name="odp-adapter", daemon=True)
    worker.start()

    # Poll in small slices so a cancellation event is honoured promptly instead
    # of only at the timeout boundary.
    slice_seconds = max(0.01, min(0.1, timeout_seconds))
    waited = 0.0
    while True:
        if cancellation is not None and cancellation.is_set():
            raise DeadlineExceeded("adapter execution was cancelled")
        remaining = timeout_seconds - waited
        if remaining <= 0:
            raise DeadlineExceeded(
                f"adapter exceeded its {timeout_seconds:g}s deadline"
            )
        step = min(slice_seconds, remaining)
        worker.join(step)
        waited += step
        if not worker.is_alive():
            break

    if "error" in box:
        raise box["error"]
    return box["result"]  # type: ignore[return-value]

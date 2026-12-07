"""Explicit task state machine for the ODP orchestration lifecycle.

Before this module the legal transitions were expressed as ad-hoc ``set``
literals at each call site (``{QUEUED, RUNNING} -> CANCELLED``). That works, but
it makes the *aggregate* lifecycle hard to reason about: it is not obvious which
transitions are legal, which are terminal, or whether a task can be revived.

A single declared table gives us four properties cheaply:

* Illegal transitions fail closed with :class:`IllegalTransition` before any
  write happens.
* Terminal states are declared once, so "this task is finished" has one answer.
* A denied transition is a *named* diagnostic event, not a policy side effect.
* Tests can assert the graph instead of re-deriving it from call sites.

This is a pure data + function module with no persistence, so it is trivially
testable and cannot introduce a dependency cycle.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Final

from .errors import ODPError


class IllegalTransition(ODPError):
    """Raised when a requested task transition is not permitted."""

    def __init__(self, source: "TaskState", target: "TaskState") -> None:
        self.source = source
        self.target = target
        super().__init__(f"illegal task transition: {source.value} -> {target.value}")


class TaskState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Declared graph. Every state appears as a key, including terminal ones, so a
# missing entry is an obvious bug rather than an accidental "allow all".
_TRANSITIONS: Final[dict[TaskState, frozenset[TaskState]]] = {
    TaskState.QUEUED: frozenset({TaskState.RUNNING, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.RUNNING: frozenset({TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.SUCCEEDED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}

TERMINAL_STATES: Final[frozenset[TaskState]] = frozenset(
    state for state, targets in _TRANSITIONS.items() if not targets
)


def legal_targets(source: TaskState) -> frozenset[TaskState]:
    """Return the states reachable from ``source`` in one step."""
    if not isinstance(source, TaskState):
        raise TypeError("source must be a TaskState")
    return _TRANSITIONS[source]


def is_terminal(state: TaskState) -> bool:
    return state in TERMINAL_STATES


def can_transition(source: TaskState, target: TaskState) -> bool:
    return target in legal_targets(source)


def require_transition(source: TaskState, target: TaskState) -> None:
    """Fail closed unless ``source -> target`` is declared legal.

    Re-asserting the current state is treated as a legal no-op so that a
    repeated cancel/close with a stale expected version still surfaces as an
    optimistic-concurrency conflict rather than a semantic state error.
    """
    if source is target:
        return
    if not can_transition(source, target):
        raise IllegalTransition(source, target)


def transition(source: TaskState | str, target: TaskState | str) -> TaskState:
    """Validate and return the target state, coercing string inputs.

    Accepting ``str`` keeps this usable from callers that store state as text,
    while still rejecting unknown values with a clear error.
    """
    try:
        src = source if isinstance(source, TaskState) else TaskState(source)
        dst = target if isinstance(target, TaskState) else TaskState(target)
    except ValueError as exc:
        raise IllegalTransition(  # type: ignore[arg-type]
            source if isinstance(source, TaskState) else TaskState.QUEUED,
            target if isinstance(target, TaskState) else TaskState.FAILED,
        ) from exc
    require_transition(src, dst)
    return dst

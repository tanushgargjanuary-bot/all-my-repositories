"""Tests for the declared task state machine."""

import unittest

from odp_core.errors import ODPError
from odp_core.state_machine import (
    IllegalTransition,
    TaskState,
    can_transition,
    is_terminal,
    legal_targets,
    require_transition,
    transition,
)


class TaskStateMachineTests(unittest.TestCase):
    def test_declared_transition_graph_is_complete(self):
        # Every state including terminal ones must appear as a key.
        for state in TaskState:
            self.assertIn(state, {TaskState.QUEUED, TaskState.RUNNING,
                                  TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED})
            self.assertIsInstance(legal_targets(state), frozenset)

    def test_terminal_states_have_no_outgoing_edges(self):
        self.assertEqual({s for s in TaskState if is_terminal(s)},
                         {TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED})
        for state in (TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED):
            self.assertEqual(legal_targets(state), frozenset())

    def test_happy_path_is_legal(self):
        self.assertTrue(can_transition(TaskState.QUEUED, TaskState.RUNNING))
        self.assertTrue(can_transition(TaskState.RUNNING, TaskState.SUCCEEDED))
        self.assertTrue(can_transition(TaskState.QUEUED, TaskState.CANCELLED))
        self.assertEqual(transition("queued", "running"), TaskState.RUNNING)

    def test_terminal_tasks_cannot_be_revived(self):
        for terminal in (TaskState.SUCCEEDED, TaskState.FAILED, TaskState.CANCELLED):
            with self.assertRaises(IllegalTransition):
                require_transition(terminal, TaskState.RUNNING)

    def test_running_cannot_skip_back_to_queued(self):
        with self.assertRaises(IllegalTransition):
            require_transition(TaskState.RUNNING, TaskState.QUEUED)

    def test_same_state_reassertion_is_a_noop(self):
        # Enables optimistic-concurrency retries to surface as conflicts.
        require_transition(TaskState.CANCELLED, TaskState.CANCELLED)
        self.assertEqual(transition(TaskState.QUEUED, TaskState.QUEUED), TaskState.QUEUED)

    def test_illegal_transition_is_an_expected_odp_error(self):
        # Ensures a future CLI/app path can map it to a clean exit instead of a
        # traceback, without changing its specific type.
        self.assertTrue(issubclass(IllegalTransition, ODPError))

    def test_unknown_state_string_is_rejected(self):
        with self.assertRaises(IllegalTransition):
            transition("queued", "teleported")


if __name__ == "__main__":
    unittest.main()

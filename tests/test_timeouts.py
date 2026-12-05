"""Tests for deadline and cooperative cancellation helpers."""

import threading
import time
import unittest

from odp_core.timeouts import DeadlineExceeded, run_with_deadline


class RunWithDeadlineTests(unittest.TestCase):
    def test_returns_result_for_fast_callable(self):
        self.assertEqual(run_with_deadline(lambda: 41 + 1, timeout_seconds=1), 42)

    def test_propagates_callable_exception_on_caller_thread(self):
        def boom():
            raise KeyError("missing")
        with self.assertRaises(KeyError):
            run_with_deadline(boom, timeout_seconds=1)

    def test_raises_when_callable_exceeds_deadline(self):
        started = time.monotonic()
        with self.assertRaises(DeadlineExceeded):
            run_with_deadline(lambda: time.sleep(5), timeout_seconds=0.2)
        # Must return promptly, not after the full sleep.
        self.assertLess(time.monotonic() - started, 2.0)

    def test_honours_cancellation_event_quickly(self):
        cancel = threading.Event()
        timer = threading.Timer(0.1, cancel.set)
        timer.start()
        try:
            with self.assertRaises(DeadlineExceeded):
                run_with_deadline(lambda: time.sleep(5), timeout_seconds=10,
                                  cancellation=cancel)
        finally:
            timer.cancel()

    def test_rejects_invalid_arguments(self):
        with self.assertRaises(ValueError):
            run_with_deadline(lambda: None, timeout_seconds=0)
        with self.assertRaises(TypeError):
            run_with_deadline(lambda: None, timeout_seconds="soon")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()

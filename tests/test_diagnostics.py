"""Tests for structured diagnostics: redaction, JSON shape and stable events."""

import io
import json
import logging
import unittest
from datetime import datetime

from odp_core.diagnostics import configure_logging, get_logger, log_event


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.stream = io.StringIO()
        configure_logging("DEBUG", stream=self.stream, force=True)

    def tearDown(self):
        # Detach the capture handler so later tests write to their own streams.
        logger = logging.getLogger("odp")
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
        configure_logging("INFO", stream=io.StringIO(), force=True)

    def _records(self):
        return [json.loads(line) for line in self.stream.getvalue().splitlines() if line]

    def test_emits_one_json_object_per_event_with_stable_fields(self):
        log_event("lease.acquire", level="DEBUG", outcome="acquired",
                  resource_id="res-1", ttl=60)
        record = self._records()[0]
        self.assertEqual(record["event"], "lease.acquire")
        self.assertEqual(record["outcome"], "acquired")
        self.assertEqual(record["level"], "DEBUG")
        self.assertEqual(record["fields"]["resource_id"], "res-1")
        self.assertEqual(record["fields"]["ttl"], 60)
        # Timestamps must be UTC and timezone-aware for downstream sorting.
        self.assertTrue(record["ts"].endswith("+00:00"))

    def test_secrets_in_message_transient_and_exception_are_redacted(self):
        try:
            raise ValueError("failed with token ghp_" + "a" * 40)
        except ValueError:
            log_event("action.execution_failed", level="ERROR", outcome="failed",
                      detail="password: hunter2hunter2", exc_info=True)
        record = self._records()[0]
        rendered = json.dumps(record)
        self.assertNotIn("hunter2hunter2", rendered)
        self.assertNotIn("a" * 40, rendered)
        self.assertIn("[REDACTED]", rendered)

    def test_nested_structures_are_sanitised_and_json_safe(self):
        # datetime is not JSON-serialisable; it must be coerced, not crash.
        log_event("scan.finish", when=datetime(2026, 1, 1), payload={"key": "sk-" + "b" * 30})
        rendered = self.stream.getvalue()
        self.assertIn("2026-01-01", rendered)
        self.assertNotIn("b" * 30, rendered)

    def test_invalid_level_and_event_name_are_rejected(self):
        with self.assertRaises(ValueError):
            log_event("x", level="LOUD")
        with self.assertRaises(ValueError):
            log_event("   ")

    def test_logger_does_not_propagate_to_root(self):
        # A host application's root handlers must not duplicate our records.
        self.assertFalse(get_logger().propagate)

    def test_configure_is_idempotent_without_force(self):
        first = get_logger()
        second = configure_logging("WARNING")
        self.assertIs(first, second)
        self.assertEqual(second.level, logging.WARNING)


if __name__ == "__main__":
    unittest.main()

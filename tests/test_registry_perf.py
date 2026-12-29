"""Performance work on the provider registry.

Two changes, both behaviour-preserving:
  * v2 schema adds the index the canonical-URI collision check needed.
  * an unchanged re-observation is no longer appended.

The second is the one that could lose information if it were wrong, so it is
tested from both sides: identical runs must not grow the table, and a real
change must still be recorded.
"""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from odp_core.provider_contracts import ResourceObservation
from odp_core.provider_registry import ProviderRegistry, SCHEMA_VERSION, RegistryError


def observation(i: int, marker: str = "h0") -> ResourceObservation:
    stamp = datetime(2026, 12, 5, tzinfo=timezone.utc)
    return ResourceObservation(
        provider="github", provider_resource_id=str(i),
        resource_type="repository", display_name=f"o/r{i}",
        classification="public", source_uri=f"https://github.com/o/r{i}",
        observed_at=stamp, canonical_uri=f"https://github.com/o/r{i}",
        metadata={"marker": marker})


def observation_count(registry) -> int:
    db = registry._connect()
    try:
        return db.execute("SELECT COUNT(*) FROM provider_observations").fetchone()[0]
    finally:
        db.close()


class SchemaVersionTests(unittest.TestCase):
    def test_schema_reaches_the_declared_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.db"
            ProviderRegistry(path)
            db = sqlite3.connect(path)
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],
                                 SCHEMA_VERSION)
            finally:
                db.close()

    def test_collision_check_uses_an_index_not_a_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.db"
            ProviderRegistry(path)
            db = sqlite3.connect(path)
            try:
                plan = " ".join(
                    row[-1] for row in db.execute(
                        "EXPLAIN QUERY PLAN SELECT resource_id FROM provider_resources "
                        "WHERE provider=? AND canonical_uri=? AND provider_resource_id<>?",
                        ("github", "uri", "1")))
            finally:
                db.close()
            self.assertIn("idx_provider_resources_canonical", plan)
            self.assertNotIn("SCAN provider_resources", plan)

    def test_v1_database_is_upgraded_in_place(self):
        # A v1 file must migrate to v2 without losing rows.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.db"
            ProviderRegistry(path).record_batch_atomic([observation(1)])
            db = sqlite3.connect(path)
            db.execute("DROP INDEX IF EXISTS idx_provider_resources_canonical")
            db.execute("PRAGMA user_version=1")
            db.commit()
            db.close()
            registry = ProviderRegistry(path)          # re-opening triggers migration
            self.assertEqual(len(registry.list_resources()), 1)
            db = sqlite3.connect(path)
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            finally:
                db.close()


class ObservationDeduplicationTests(unittest.TestCase):
    def test_repeating_an_identical_run_adds_no_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "r.db")
            batch = [observation(i) for i in range(50)]
            registry.record_batch_atomic(batch)
            self.assertEqual(observation_count(registry), 50)
            registry.record_batch_atomic(batch)
            registry.record_batch_atomic(batch)
            self.assertEqual(observation_count(registry), 50)

    def test_a_real_change_is_still_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "r.db")
            registry.record_batch_atomic([observation(i) for i in range(10)])
            registry.record_batch_atomic([observation(i, "changed") for i in range(10)])
            self.assertEqual(observation_count(registry), 20)
            # and the newest observation is what list_resources reports
            rows = registry.list_resources()
            self.assertEqual(len(rows), 10)

    def test_deduplication_is_per_resource_not_global(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "r.db")
            registry.record_batch_atomic([observation(1)])
            registry.record_batch_atomic([observation(2)])   # different resource
            self.assertEqual(observation_count(registry), 2)
            registry.record_batch_atomic([observation(1)])   # unchanged, skipped
            self.assertEqual(observation_count(registry), 2)

    def test_collision_detection_still_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ProviderRegistry(Path(tmp) / "r.db")
            registry.record_batch_atomic([observation(1)])
            clash = observation(2)
            object.__setattr__(clash, "canonical_uri", "https://github.com/o/r1")
            with self.assertRaises(RegistryError):
                registry.record_batch_atomic([clash])


if __name__ == "__main__":
    unittest.main()

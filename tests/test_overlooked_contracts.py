"""Contract pins for the parts AUDIT_PARTS.md left unaudited.

* tests/phase1 gate scripts reference Rust crates (ultron-core, ...) that
  do not exist in this repository -- they live in Ultron-Jarvis. The
  scripts are byte-identical reference copies kept in sync here; this
  test pins the referenced package set and the canonical vector counts
  so silent drift (or a typo'd crate name) fails loudly instead of
  rotting unnoticed.
* migrations/001_init.sql claimed "not yet run against a real database
  by the test suite" -- it is now applied to a real SQLite database and
  its CHECK constraints probed.
* codespace_verify.py crashed with FileNotFoundError when cargo was
  absent instead of returning its documented exit-2 environment result.
"""

import importlib.util
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

# Crates that exist in Ultron-Jarvis (crates/ultron-*), never in this hub.
KNOWN_JARVIS_CRATES = {
    "ultron-authority", "ultron-cdp", "ultron-core", "ultron-execution",
    "ultron-ipc", "ultron-memory", "ultron-proto", "ultron-supervisor",
}


class Phase1GateHygieneTests(unittest.TestCase):
    def test_fifteen_gates_reference_only_known_jarvis_crates(self):
        gates = sorted((ROOT / "tests" / "phase1").glob("gate_*.sh"))
        self.assertEqual(len(gates), 15)
        referenced = set()
        for gate in gates:
            referenced.update(
                re.findall(r"cargo\s+(?:test|build)[^\n]*?-p\s+([A-Za-z0-9_-]+)",
                           gate.read_text(encoding="utf-8"))
            )
        self.assertEqual(referenced - KNOWN_JARVIS_CRATES, set())
        # The gates that anchor the blueprint's safety claims must keep
        # referencing the crates those claims are about.
        for required in ("ultron-core", "ultron-memory", "ultron-proto",
                         "ultron-supervisor", "ultron-ipc"):
            self.assertIn(required, referenced)

    def test_canonical_vector_counts(self):
        dump = ROOT / "tests" / "phase1" / "canonical_dump"
        bins = [p for p in dump.iterdir() if re.fullmatch(r"\d+\.bin", p.name)]
        self.assertEqual(len(bins), 1000)
        vectors = ROOT / "tests" / "phase1" / "canonical_vectors"
        self.assertTrue((vectors / "canonical_vectors.json").exists())
        self.assertEqual(len(list(vectors.glob("*.bin"))), 4)


class MigrationTests(unittest.TestCase):
    def _db(self) -> sqlite3.Connection:
        con = sqlite3.connect(":memory:")
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(
            (ROOT / "migrations" / "001_init.sql").read_text(encoding="utf-8")
        )
        return con

    def test_migration_applies_and_creates_the_blueprint_tables(self):
        con = self._db()
        tables = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        self.assertTrue(
            {"events", "beliefs", "causal_edges", "write_queue", "keyring"}
            <= tables
        )

    def test_voice_transcript_check_constraint(self):
        con = self._db()
        insert = (
            "INSERT INTO events (causal_seq, dag_node_id, intent_hash,"
            " proof_hash, outcome, timestamp_ns, provenance)"
            " VALUES (?, ?, x'aa', x'bb', 'VOICE_TRANSCRIPT', 1, 'USER_TYPED')"
        )
        con.execute(insert, (1, None))  # transcript without a DAG node: OK
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute(insert, (2, "node-1"))  # ...with a node: rejected
        with self.assertRaises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO events (causal_seq, dag_node_id, intent_hash,"
                " proof_hash, outcome, timestamp_ns, provenance) VALUES"
                " (3, NULL, x'aa', x'bb', 'ALLOWED', 1, 'USER_TYPED')"
            )  # tool outcome without a node: rejected


class CodespaceVerifyTests(unittest.TestCase):
    def _module(self):
        spec = importlib.util.spec_from_file_location(
            "codespace_verify", ROOT / "codespace_verify.py"
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod  # dataclasses resolve via sys.modules
        spec.loader.exec_module(mod)
        return mod

    def test_cratesio_check_without_cargo_is_error_not_crash(self):
        mod = self._module()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"PATH": "/nonexistent-dir-xyz"}):
                result = mod.check_cratesio(Path(tmp))
        self.assertEqual(result.status, "error")
        self.assertIn("cargo", result.detail)
        report = mod.VerifyReport(repo="probe", run_id="test")
        report.checks.append(result)
        self.assertEqual(report.exit_code(), 2)  # documented env-missing path


if __name__ == "__main__":
    unittest.main()

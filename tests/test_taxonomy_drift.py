"""Tests for tools/taxonomy_drift.py (SYS11 flagship, fractal batch D1).

Synthetic proto/SQL strings exercise the deterministic paths; one test pins
the real repo pairing (Provenance enum <-> provenance column) structurally so
the known drift surface stays visible instead of silently changing shape.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    path = ROOT / "tools" / "taxonomy_drift.py"
    spec = importlib.util.spec_from_file_location("taxonomy_drift", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["taxonomy_drift"] = module
    spec.loader.exec_module(module)
    return module


td = _load()

PROTO_CLEAN = """
syntax = "proto3";
message Intent {
  string tool_name = 1;
  optional string rationale = 2;
}
enum Provenance {
  PROVENANCE_UNSPECIFIED = 0;
  PROVENANCE_USER_TYPED = 1;
}
"""

SQL_CLEAN = """
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  tool_name TEXT,
  rationale TEXT,
  provenance TEXT,
  CHECK (provenance IN ('UNSPECIFIED', 'USER_TYPED'))
);
"""


class TaxonomyDriftTests(unittest.TestCase):
    def test_clean_schemas_have_no_findings(self) -> None:
        findings = td.diff_schemas(td.parse_proto(PROTO_CLEAN), td.parse_sql(SQL_CLEAN))
        self.assertEqual(findings, [])
        self.assertEqual(td.exit_code_for(findings), 0)

    def test_enum_value_missing_in_sql_is_breaking_and_routed(self) -> None:
        sql = SQL_CLEAN.replace(", 'USER_TYPED'", "")
        findings = td.diff_schemas(td.parse_proto(PROTO_CLEAN), td.parse_sql(sql))
        breaking = [f for f in findings if f.severity == "breaking"]
        self.assertEqual(len(breaking), 1)
        self.assertEqual(breaking[0].kind, "enum_value_missing_in_sql")
        self.assertIn("provenance", breaking[0].owner)
        self.assertEqual(td.exit_code_for(findings), 2)

    def test_sql_only_column_is_warning(self) -> None:
        sql = SQL_CLEAN.replace("rationale TEXT,", "rationale TEXT,\n  secret_note TEXT,")
        findings = td.diff_schemas(td.parse_proto(PROTO_CLEAN), td.parse_sql(sql))
        warnings = [f for f in findings if f.severity == "warning"]
        self.assertEqual([f.subject for f in warnings], ["events.secret_note"])

    def test_rename_vs_delete_vs_renumber_by_field_number(self) -> None:
        baseline_proto = """
        message Intent {
          string tool_name = 1;
          int64 timestamp_ns = 2;
          string resource_uri = 3;
        }
        """
        current_proto = """
        message Intent {
          string name = 1;
          string resource_uri = 7;
        }
        """
        findings = td.diff_schemas(td.parse_proto(current_proto), td.parse_sql(SQL_CLEAN),
                                   td.parse_proto(baseline_proto))
        by_kind = {f.kind: f for f in findings}
        self.assertEqual(by_kind["field_renamed"].severity, "warning")
        self.assertEqual(by_kind["field_deleted"].severity, "breaking")
        self.assertEqual(by_kind["field_renumbered"].severity, "breaking")

    def test_type_change_at_same_number_is_breaking(self) -> None:
        baseline = "message M { string a = 1; }"
        current = "message M { int64 a = 1; }"
        findings = td.diff_schemas(td.parse_proto(current), td.parse_sql(""),
                                   td.parse_proto(baseline))
        kinds = {f.kind for f in findings}
        self.assertIn("field_type_changed", kinds)

    def test_multiline_check_or_is_not_a_column(self) -> None:
        sql = ("CREATE TABLE events (\n"
               "  id INTEGER PRIMARY KEY,\n"
               "  tool_name TEXT,\n"
               "  rationale TEXT,\n"
               "  provenance TEXT,\n"
               "  CHECK ( (tool_name = 'x' AND tool_name IS NOT NULL)\n"
               "       OR (tool_name IS NULL) ),\n"
               "  CHECK (provenance IN ('UNSPECIFIED', 'USER_TYPED'))\n"
               ");\n")
        findings = td.diff_schemas(td.parse_proto(PROTO_CLEAN), td.parse_sql(sql))
        subjects = {f.subject for f in findings}
        self.assertNotIn("events.OR", subjects)
        self.assertNotIn("events.AND", subjects)

    def test_storage_only_table_is_one_info_not_column_warnings(self) -> None:
        sql = (SQL_CLEAN +
               "CREATE TABLE beliefs (\n"
               "  id INTEGER PRIMARY KEY,\n"
               "  confidence REAL NOT NULL,\n"
               "  state TEXT NOT NULL\n"
               ");\n")
        findings = td.diff_schemas(td.parse_proto(PROTO_CLEAN), td.parse_sql(sql))
        infos = [f for f in findings if f.kind == "storage_only_table"]
        self.assertEqual([f.subject for f in infos], ["beliefs"])
        self.assertEqual(infos[0].severity, "info")
        self.assertEqual([f for f in findings if f.subject.startswith("beliefs.")], [])

    def test_cli_exit_codes(self) -> None:
        tool = ROOT / "tools" / "taxonomy_drift.py"
        with tempfile.TemporaryDirectory() as tmp:
            proto_path = Path(tmp) / "x.proto"
            sql_path = Path(tmp) / "x.sql"
            proto_path.write_text(PROTO_CLEAN, encoding="utf-8")
            sql_path.write_text(SQL_CLEAN, encoding="utf-8")
            clean = subprocess.run(
                [sys.executable, str(tool), "--proto", str(proto_path),
                 "--sql", str(sql_path), "--format", "json"],
                capture_output=True, text=True, check=False)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            self.assertEqual(json.loads(clean.stdout)["counts"]["breaking"], 0)
            sql_path.write_text(SQL_CLEAN.replace(", 'USER_TYPED'", ""), encoding="utf-8")
            drifted = subprocess.run(
                [sys.executable, str(tool), "--proto", str(proto_path),
                 "--sql", str(sql_path)],
                capture_output=True, text=True, check=False)
            self.assertEqual(drifted.returncode, 2)
            self.assertIn("breaking", drifted.stdout)

    def test_real_repo_provenance_pairing(self) -> None:
        proto = td.parse_proto((ROOT / "proto/ultron/v1/tool_call.proto").read_text("utf-8"))
        sql = td.parse_sql((ROOT / "migrations/001_init.sql").read_text("utf-8"))
        pairs = td.pair_enums(proto, sql)
        self.assertEqual(pairs.get("Provenance"), "provenance")
        findings = td.diff_schemas(proto, sql)
        for finding in findings:
            self.assertIn(finding.severity, td.SEVERITIES)
            self.assertTrue(finding.owner)


if __name__ == "__main__":
    unittest.main()

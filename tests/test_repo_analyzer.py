import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from odp_core.cli import main
from odp_core.repo_analyzer import analyze_local_repository


class RepoAnalyzerTests(unittest.TestCase):
    def test_analyzes_python_and_js_manifests_without_executing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_app.py").write_text("pass\n", encoding="utf-8")
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "demo"\ndependencies = ["requests>=2.0"]\n',
                encoding="utf-8",
            )
            (root / "package.json").write_text(
                '{"dependencies": {"react": "^18.0.0"}, "devDependencies": {"vitest": "^1.0.0"}}',
                encoding="utf-8",
            )

            report = analyze_local_repository(root)
            self.assertEqual(report.languages["Python"], 2)
            self.assertIn("pyproject.toml", report.manifests)
            self.assertIn("package.json", report.manifests)
            self.assertEqual(report.dependencies["python_pyproject"], ["requests>=2.0"])
            self.assertEqual(report.dependencies["npm"], ["react", "vitest"])
            self.assertTrue(report.has_tests)
            self.assertTrue(report.has_ci)
            self.assertFalse(report.truncated)

    def test_cli_analyze_outputs_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text("x = 1\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["analyze", "--path", str(root)])
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["file_count"], 1)
            self.assertEqual(payload["languages"]["Python"], 1)

    def test_audit_repo_and_portfolio_summary(self):
        from datetime import datetime, timezone
        from odp_core.provider_contracts import ResourceObservation
        from odp_core.provider_registry import ProviderRegistry

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["audit-repo", "--path", str(root)])
            self.assertEqual(code, 0)
            audit = json.loads(out.getvalue())
            self.assertEqual(audit["score"], "2/6")
            self.assertIn("has_dependabot", audit["missing"])

            db = Path(tmp) / "registry.sqlite3"
            obs = ResourceObservation(
                provider="github", provider_resource_id="1", resource_type="repository",
                display_name="owner/demo", classification="internal",
                source_uri="https://github.com/owner/demo",
                canonical_uri="https://github.com/owner/demo",
                observed_at=datetime.now(timezone.utc),
                metadata={"full_name": "owner/demo"},
            )
            ProviderRegistry(db).record_batch((obs,))
            out2 = io.StringIO()
            with redirect_stdout(out2):
                code2 = main(["portfolio-summary", "--db", str(db)])
            self.assertEqual(code2, 0)
            summary = json.loads(out2.getvalue())
            self.assertEqual(summary["total_resources"], 1)
            self.assertEqual(summary["by_provider"]["github"], 1)

    def test_analyze_rejects_non_positive_max_files(self):
        with self.assertRaises(ValueError):
            analyze_local_repository(".", max_files=0)

    def test_export_portfolio_snapshot_writes_json(self):
        from datetime import datetime, timezone
        from odp_core.provider_contracts import ResourceObservation
        from odp_core.provider_registry import ProviderRegistry

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "registry.sqlite3"
            out_file = Path(tmp) / "snapshot.json"
            obs = ResourceObservation(
                provider="github", provider_resource_id="99", resource_type="repository",
                display_name="owner/private-repo", classification="internal",
                source_uri="https://github.com/owner/private-repo",
                canonical_uri="https://github.com/owner/private-repo",
                observed_at=datetime.now(timezone.utc),
                metadata={"full_name": "owner/private-repo"},
            )
            ProviderRegistry(db).record_batch((obs,))
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["export-snapshot", "--db", str(db), "--out", str(out_file)])
            self.assertEqual(code, 0)
            snap = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(snap["total_resources"], 1)
            self.assertEqual(snap["repositories"][0]["display_name"], "owner/private-repo")

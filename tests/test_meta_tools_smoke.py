"""Overlooked-depth smoke tests for src/meta_tools.

AUDIT_PARTS.md claimed every meta-tool was "tested with --dry-run", but
most meta_tools modules had no test at all, and the two generators that
WRITE into their target (doc_generator, test_generator) had no --dry-run
flag at all -- running them "to test" mutated the target tree. This file
pins: every tool module imports and exposes main(), the generators'
--dry-run writes nothing, security_remediator's fix path applies a patch
end-to-end (it previously crashed on an undefined sha256_text once a
finding actually reached the patch step), and the shared _core substrate
(FileLock, sha256_text) works.
"""

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

TOOL_MODULES = [
    "api_contract", "archaeologist", "architecture_drift", "bridge",
    "bug_fixer", "bug_hunter", "bug_scanner", "cargo_check", "ci_healer",
    "dependency_planner", "doc_generator", "doc_sync", "heal_orchestrator",
    "perf_profiler", "performance_optimizer", "security_remediator",
    "security_scanner", "test_evolution", "test_generator",
]


class MetaToolsImportTests(unittest.TestCase):
    def test_every_tool_module_imports_and_exposes_main(self):
        import importlib

        for name in TOOL_MODULES:
            with self.subTest(tool=name):
                mod = importlib.import_module(f"meta_tools.{name}")
                self.assertTrue(callable(getattr(mod, "main", None)), name)

    def test_help_exits_zero_for_the_generators_and_remediator(self):
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        for name in ("doc_generator", "test_generator", "security_remediator"):
            with self.subTest(tool=name):
                proc = subprocess.run(
                    [sys.executable, "-m", f"meta_tools.{name}", "--help"],
                    capture_output=True, text=True, timeout=60, cwd=ROOT, env=env,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("--dry-run", proc.stdout)


class GeneratorDryRunTests(unittest.TestCase):
    def _target(self, tmp: str) -> Path:
        target = Path(tmp) / "pkg"
        target.mkdir()
        (target / "sample.py").write_text(
            '"""Sample."""\n\n\ndef widget(x):\n    """A widget."""\n    return x + 1\n',
            encoding="utf-8",
        )
        return target

    def test_doc_generator_dry_run_writes_nothing(self):
        from meta_tools.doc_generator import generate_docs

        with tempfile.TemporaryDirectory() as tmp:
            target = self._target(tmp)
            generate_docs(target, dry_run=True)
            self.assertFalse((target / "docs").exists())

    def test_doc_generator_default_still_writes(self):
        from meta_tools.doc_generator import generate_docs

        with tempfile.TemporaryDirectory() as tmp:
            target = self._target(tmp)
            generate_docs(target)
            self.assertTrue((target / "docs" / "sample.md").exists())

    def test_test_generator_dry_run_writes_nothing(self):
        from meta_tools.test_generator import generate_tests

        with tempfile.TemporaryDirectory() as tmp:
            target = self._target(tmp)
            generate_tests(target, dry_run=True)
            self.assertFalse((target / "tests").exists())

    def test_test_generator_default_still_writes(self):
        from meta_tools.test_generator import generate_tests

        with tempfile.TemporaryDirectory() as tmp:
            target = self._target(tmp)
            generate_tests(target)
            self.assertTrue((target / "tests" / "test_sample.py").exists())


class SecurityRemediatorFixTests(unittest.TestCase):
    def test_fix_applies_shell_true_patch_under_permissive_policy(self):
        """Regression: fix() raised NameError (sha256_text undefined)
        for any finding that reached the patch step."""
        from meta_tools import AuditLog, Finding, Report, load_config
        from meta_tools._core.transaction import TransactionStore
        from meta_tools.policy import Policy
        from meta_tools.security_remediator import fix

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "run.py"
            target.write_text(
                'import subprocess\nsubprocess.run("ls -la", shell=True)\n',
                encoding="utf-8",
            )
            finding = Finding(
                file=str(target), line=2, column=1,
                tool="security_remediator", pattern="python_shell_true",
                severity="high", message="probe", suggestion="shell=False",
                fixable=True, confidence=0.95,
                fingerprint=Finding.make_fingerprint(
                    str(target), 2, "python_shell_true"
                ),
                review_required=False,
            )
            report = Report(
                tool="security_remediator", target=tmp, repo_rev="test"
            )
            report.findings.append(finding)
            policy = Policy(
                auto_patch_paths=[],
                review_required_paths=[],
                auto_patch_severities=["high"],
                review_required_severities=[],
                min_confidence_auto_patch=0.5,
            )
            result = fix(
                report, apply=True, config=load_config(Path(tmp)),
                policy=policy, store=TransactionStore(Path(tmp)),
                audit=AuditLog(Path(tmp)),
            )
            self.assertEqual(result["applied"], 1, result["skipped_findings"])
            patched = target.read_text(encoding="utf-8")
            self.assertIn("shell=False", patched)
            self.assertNotIn("shell=True", patched)


class CoreSubstrateTests(unittest.TestCase):
    def test_sha256_text_matches_hashlib(self):
        from meta_tools import sha256_text

        self.assertEqual(
            sha256_text("abc"), hashlib.sha256(b"abc").hexdigest()
        )

    def test_filelock_roundtrip(self):
        from meta_tools import FileLock

        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "tool.lock"
            with FileLock(lock_path):
                self.assertTrue(lock_path.exists())


if __name__ == "__main__":
    unittest.main()

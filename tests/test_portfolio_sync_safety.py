"""Regression tests for the portfolio-sync publication boundary."""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


class PortfolioSyncSafetyTests(unittest.TestCase):
    def test_manual_runs_are_restricted_to_main_for_both_jobs(self):
        workflow = yaml.safe_load(
            (ROOT / ".github" / "workflows" / "portfolio-sync.yml").read_text(encoding="utf-8")
        )
        jobs = workflow["jobs"]
        for job_name in ("discover", "publish"):
            with self.subTest(job=job_name):
                condition = jobs[job_name].get("if", "")
                self.assertIn(
                    "github.ref == 'refs/heads/main'",
                    condition,
                    f"{job_name} must not publish data generated from a feature branch",
                )


if __name__ == "__main__":
    unittest.main()

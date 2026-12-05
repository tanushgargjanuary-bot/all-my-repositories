import tempfile
import unittest
from pathlib import Path

from odp_core.vision_ops import (
    ExternalLinkStore,
    build_dependency_graph,
    cleanup_suggestions,
    launch_project,
    weekly_shipped_digest,
)


class VisionOpsTests(unittest.TestCase):
    def test_dependency_graph_maps_shared_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            r1 = Path(tmp) / "repo1"
            r2 = Path(tmp) / "repo2"
            r1.mkdir()
            r2.mkdir()
            (r1 / "pyproject.toml").write_text('[project]\nname="r1"\ndependencies=["httpx>=0.25"]\n', encoding="utf-8")
            (r2 / "pyproject.toml").write_text('[project]\nname="r2"\ndependencies=["httpx>=0.24"]\n', encoding="utf-8")
            graph = build_dependency_graph([r1, r2])
            self.assertEqual(graph["repository_count"], 2)
            self.assertEqual(len(graph["impact_by_package"]["httpx"]), 2)

    def test_launch_project_and_cleanup_suggestions(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpl = Path(tmp) / "tmpl"
            tmpl.mkdir()
            (tmpl / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            proj = Path(tmp) / "new-proj"
            res = launch_project(proj, "New Project", template_dir=tmpl)
            self.assertIn("AGENTS.md", res["files_created"])
            self.assertIn("README.md", res["files_created"])

            stub = Path(tmp) / "stub"
            stub.mkdir()
            clean = cleanup_suggestions([stub])
            self.assertEqual(clean["suggestion_count"], 1)
            self.assertIn("empty_or_stub", clean["suggestions"][0]["reasons"])

    def test_weekly_digest_and_external_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "reg.sqlite3"
            wf = Path(tmp) / "wf.sqlite3"
            digest = weekly_shipped_digest(reg, wf, days=7)
            self.assertEqual(digest["days"], 7)

            store = ExternalLinkStore(wf)
            store.link("repo-1", "linear", "LIN-42", "Ship central terminal")
            links = store.list_links("repo-1")
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0]["external_id"], "LIN-42")

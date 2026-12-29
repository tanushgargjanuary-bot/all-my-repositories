"""End-to-end CLI/terminal tests for local portfolio workflows and arg contracts.

These tests call the real parser through ``main()`` or the terminal's injected
runner, so an argument-name mismatch between the terminal and the CLI fails the
suite instead of failing the operator.
"""

import contextlib
import io
import json
import pathlib
import tempfile
import unittest

from odp_core.cli import main
from odp_core.terminal import RepositoryTerminal


class TerminalArgumentContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.calls = []
        self.term = RepositoryTerminal(
            registry_db=str(pathlib.Path(self.tmp.name) / "reg.db"),
            workflow_db=str(pathlib.Path(self.tmp.name) / "wf.db"),
            runner=lambda argv: (self.calls.append(list(argv)), 0)[1],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_show_uses_positional_repository(self):
        self.term.onecmd("show owner/demo")
        self.assertEqual(self.calls[-1][0], "repos-show")
        self.assertNotIn("--repo", self.calls[-1])
        self.assertIn("owner/demo", self.calls[-1])

    def test_context_supplies_required_output_path(self):
        self.term.onecmd("context owner/demo")
        argv = self.calls[-1]
        self.assertEqual(argv[0], "context")
        self.assertIn("--output", argv)
        self.assertIn("owner/demo", argv)

    def test_unparseable_quotes_do_not_escape_the_terminal(self):
        # The terminal must not raise out of onecmd() on a malformed line; either
        # it reports a parse error or it forwards the raw text to the CLI. The
        # explicit expectation: both lines are absorbed and the terminal still
        # dispatches a well-formed command afterwards.
        self.term.onecmd('show "unterminated')
        self.term.onecmd("show 'also unterminated")
        self.term.onecmd("show owner/demo")
        self.assertEqual(self.calls[-1][0], "repos-show")
        self.assertIn("owner/demo", self.calls[-1])


class LocalPortfolioEndToEndTests(unittest.TestCase):
    def test_discover_local_then_list_and_show(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "project"
            (root / "app").mkdir(parents=True)
            (root / "README.md").write_text("# demo\n", encoding="utf-8")
            db = pathlib.Path(tmp) / "registry.sqlite3"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = main(["discover-local", "--root", str(root), "--db", str(db)])
            self.assertEqual(code, 0)
            recorded = json.loads(buffer.getvalue())
            self.assertGreaterEqual(recorded["resources_recorded"], 1)

            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.assertEqual(main(["repos-list", "--db", str(db)]), 0)
            listed = json.loads(buffer.getvalue())
            # Local projects are first-class portfolio entries.
            self.assertGreaterEqual(listed["count"], 1)
            names = {row["resource_type"] for row in listed["repositories"]}
            self.assertEqual(names, {"directory_root"})

            name = listed["repositories"][0]["display_name"]
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.assertEqual(main(["repos-show", "--db", str(db), name]), 0)
            self.assertEqual(json.loads(buffer.getvalue())["display_name"], name)


if __name__ == "__main__":
    unittest.main()

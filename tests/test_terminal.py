import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock

from odp_core.cli import main
from odp_core.terminal import RepositoryTerminal


class RepositoryTerminalTests(unittest.TestCase):
    def test_status_and_use_commands_update_session_defaults(self):
        out = io.StringIO()
        term = RepositoryTerminal(stdout=out)
        term.onecmd("status")
        self.assertIn("registry_db: registry/registry.sqlite3", out.getvalue())

        out.truncate(0)
        out.seek(0)
        term.onecmd("use registry /tmp/custom.sqlite3")
        term.onecmd("use owner alice")
        term.onecmd("status")
        rendered = out.getvalue()
        self.assertIn("registry_db: /tmp/custom.sqlite3", rendered)
        self.assertIn("owner:       alice", rendered)

    def test_shorthand_commands_delegate_to_cli_runner(self):
        runner = MagicMock(return_value=0)
        out = io.StringIO()
        term = RepositoryTerminal(
            registry_db="/tmp/reg.sqlite3",
            workflow_db="/tmp/wf.sqlite3",
            owner="bob",
            runner=runner,
            stdout=out,
        )

        term.onecmd("repos demo")
        runner.assert_called_with(["repos-list", "--db", "/tmp/reg.sqlite3", "--query", "demo"])

        # ``repository`` is a positional CLI argument and ``context`` requires
        # --output; the previous --repo form always failed argparse validation.
        term.onecmd("show owner/demo")
        runner.assert_called_with(["repos-show", "--db", "/tmp/reg.sqlite3", "owner/demo"])

        term.onecmd("context owner/demo")
        argv = runner.call_args[0][0]
        self.assertEqual(argv[:3], ["context", "--db", "/tmp/reg.sqlite3"])
        self.assertIn("owner/demo", argv)
        self.assertIn("--output", argv)

        term.onecmd("tasks")
        runner.assert_called_with(["task-list", "--workflow-db", "/tmp/wf.sqlite3", "--owner", "bob"])

        term.onecmd("history")
        runner.assert_called_with(["scan-history", "--registry-db", "/tmp/reg.sqlite3"])

    def test_direct_subcommand_and_run_forward_arguments(self):
        runner = MagicMock(return_value=0)
        out = io.StringIO()
        term = RepositoryTerminal(runner=runner, stdout=out)

        term.onecmd("run scan-history --registry-db /tmp/r.sqlite3")
        runner.assert_called_with(["scan-history", "--registry-db", "/tmp/r.sqlite3"])

        term.onecmd("scan-history --registry-db /tmp/r.sqlite3")
        runner.assert_called_with(["scan-history", "--registry-db", "/tmp/r.sqlite3"])

        term.onecmd("repos-list --db /tmp/r.sqlite3")
        runner.assert_called_with(["repos-list", "--db", "/tmp/r.sqlite3"])

    def test_cli_shell_subcommand_parses_and_exits_cleanly(self):
        with io.StringIO("exit\n") as fake_in, io.StringIO() as fake_out:
            with unittest.mock.patch("sys.stdin", fake_in), redirect_stdout(fake_out):
                code = main(["shell", "--owner", "tanush"])
            self.assertEqual(code, 0)
            self.assertIn("ODP Repository Terminal", fake_out.getvalue())

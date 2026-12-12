"""Assertions about the checking-tool policy recorded in docs/CHECKING_TOOLS.md.

Two rules are enforced here because they are the ones a scanner found and a
regression would silently undo:

* the read-only server binds to loopback by default (personal, single-machine
  tool; a non-loopback default is reachable from the whole network);
* invariants use real raises, not `assert`, which disappears under `python -O`.
"""
import inspect
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from odp_core import cli, orchestration, server  # noqa: E402


class LoopbackDefaultTests(unittest.TestCase):
    def test_the_server_defaults_to_loopback(self):
        signature = inspect.signature(server.serve_portfolio)
        self.assertEqual(signature.parameters["host"].default, "127.0.0.1")

    def test_the_cli_defaults_to_loopback(self):
        """Asserted on the CLI source because the parser is built inside main()."""
        text = pathlib.Path(cli.__file__).read_text(encoding="utf-8")
        self.assertIn('serve.add_argument("--host", default="127.0.0.1")', text)
        self.assertNotIn('serve.add_argument("--host", default="0.0.0.0")', text)

    def test_the_converter_still_defaults_to_loopback(self):
        from odp_core import converter_web
        signature = inspect.signature(converter_web.serve_converter)
        self.assertEqual(signature.parameters["host"].default, "127.0.0.1")


class NoBareAssertTests(unittest.TestCase):
    def test_the_task_transition_invariant_is_a_real_raise(self):
        source = inspect.getsource(orchestration)
        self.assertNotIn("assert updated is not None", source)

    def test_the_invariant_names_the_failure(self):
        source = inspect.getsource(orchestration)
        self.assertIn("disappeared immediately after its transition", source)


if __name__ == "__main__":
    unittest.main()

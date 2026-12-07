"""Interactive terminal (REPL) for the ODP central repository control plane."""

from __future__ import annotations

import cmd
import shlex
import sys
from pathlib import Path
from typing import Callable, Sequence


class RepositoryTerminal(cmd.Cmd):
    """Interactive shell for browsing and operating on the repository portfolio."""

    intro = (
        "ODP Repository Terminal. Type 'help' for commands, 'status' for session defaults, "
        "or 'exit' to quit."
    )
    prompt = "odp> "
    identchars = cmd.Cmd.identchars + "-"

    def __init__(
        self,
        *,
        registry_db: str = "registry/registry.sqlite3",
        workflow_db: str = "registry/workflow.sqlite3",
        owner: str = "owner",
        actor: str = "owner",
        runner: Callable[[Sequence[str]], int] | None = None,
        stdin=None,
        stdout=None,
    ) -> None:
        super().__init__(stdin=stdin, stdout=stdout)
        self.registry_db = registry_db
        self.workflow_db = workflow_db
        self.owner = owner
        self.actor = actor
        self._runner = runner

    def _run_odp(self, argv: list[str]) -> int:
        if self._runner is None:
            from odp_core.cli import main as cli_main
            runner = cli_main
        else:
            runner = self._runner
        try:
            return runner(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
            return code

    def emptyline(self) -> bool:
        return False

    def do_exit(self, _arg: str) -> bool:
        """Exit the repository terminal."""
        return True

    def do_quit(self, _arg: str) -> bool:
        """Exit the repository terminal."""
        return True

    def do_EOF(self, _arg: str) -> bool:
        """Exit on Ctrl-D."""
        self.stdout.write("\n")
        return True

    def do_status(self, _arg: str) -> None:
        """Show current session defaults."""
        self.stdout.write(
            f"registry_db: {self.registry_db}\n"
            f"workflow_db: {self.workflow_db}\n"
            f"owner:       {self.owner}\n"
            f"actor:       {self.actor}\n"
        )

    def do_use(self, arg: str) -> None:
        """Set a session default: use <registry|workflow|owner|actor> <value>."""
        parts = shlex.split(arg)
        if len(parts) != 2:
            self.stdout.write("Usage: use <registry|workflow|owner|actor> <value>\n")
            return
        key, value = parts
        if key == "registry":
            self.registry_db = value
        elif key == "workflow":
            self.workflow_db = value
        elif key == "owner":
            self.owner = value
        elif key == "actor":
            self.actor = value
        else:
            self.stdout.write(f"Unknown setting: {key}\n")
            return
        self.stdout.write(f"Set {key} = {value}\n")

    def do_repos(self, arg: str) -> None:
        """List or search repositories: repos [query]."""
        argv = ["repos-list", "--db", self.registry_db]
        query = arg.strip()
        if query:
            argv.extend(["--query", query])
        self._run_odp(argv)

    def do_show(self, arg: str) -> None:
        """Show one repository: show <OWNER/REPO>."""
        repo = arg.strip()
        if not repo:
            self.stdout.write("Usage: show <OWNER/REPO>\n")
            return
        # ``repository`` is a positional argument on the CLI; passing --repo
        # made this command fail with an argparse error every time.
        self._run_odp(["repos-show", "--db", self.registry_db, repo])

    def do_context(self, arg: str) -> None:
        """Generate a context packet for a repository: context <OWNER/REPO>."""
        repo = arg.strip()
        if not repo:
            self.stdout.write("Usage: context <OWNER/REPO>\n")
            return
        # The CLI also requires an --output path for context packets.
        out = Path("registry") / "reports" / f"context-{repo.replace('/', '-')}.md"
        self._run_odp(["context", "--db", self.registry_db, repo, "--output", str(out)])

    def do_tasks(self, _arg: str) -> None:
        """List tasks for the current session owner."""
        self._run_odp(["task-list", "--workflow-db", self.workflow_db, "--owner", self.owner])

    def do_history(self, _arg: str) -> None:
        """Show recent portfolio discovery runs."""
        self._run_odp(["scan-history", "--registry-db", self.registry_db])

    def do_health(self, _arg: str) -> None:
        """Check SQLite database integrity for the session registry_db."""
        if not Path(self.registry_db).exists():
            self.stdout.write(f"Registry database not found: {self.registry_db}\n")
            return
        self._run_odp(["health", "--db", self.registry_db])

    def do_analyze(self, arg: str) -> None:
        """Analyze a local repository's structure and dependencies: analyze [path]."""
        target = arg.strip() or "."
        self._run_odp(["analyze", "--path", target])

    def do_audit(self, arg: str) -> None:
        """Audit a local repository for CI, tests, AGENTS.md, dependabot, and pre-commit: audit [path]."""
        target = arg.strip() or "."
        self._run_odp(["audit-repo", "--path", target])

    def do_summary(self, _arg: str) -> None:
        """Summarize all indexed repositories in the session registry_db."""
        self._run_odp(["portfolio-summary", "--db", self.registry_db])

    def do_run(self, arg: str) -> None:
        """Run any odp CLI subcommand directly: run <subcommand> [args...]."""
        parts = shlex.split(arg)
        if not parts:
            self.stdout.write("Usage: run <subcommand> [args...]\n")
            return
        self._run_odp(parts)

    def default(self, line: str) -> None:
        """Forward unrecognized commands directly to the odp CLI."""
        try:
            parts = shlex.split(line)
        except ValueError as exc:
            self.stdout.write(f"Parse error: {exc}\n")
            return
        if not parts:
            return
        self._run_odp(parts)


def run_terminal(
    *,
    registry_db: str = "registry/registry.sqlite3",
    workflow_db: str = "registry/workflow.sqlite3",
    owner: str = "owner",
    actor: str = "owner",
) -> int:
    """Start the interactive repository terminal."""
    term = RepositoryTerminal(
        registry_db=registry_db,
        workflow_db=workflow_db,
        owner=owner,
        actor=actor,
    )
    while True:
        try:
            term.cmdloop()
            break
        except KeyboardInterrupt:
            sys.stdout.write("\nInterrupted. Type 'exit' or Ctrl-D to quit.\n")
            term.intro = ""
    return 0

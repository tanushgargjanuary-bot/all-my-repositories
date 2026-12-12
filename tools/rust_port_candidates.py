"""Find the functions worth moving from Python to Rust — and prove it with timings.

Why this exists
---------------
"Rewrite it in Rust" fails when it starts from the whole program. It works when it
starts from a measured hot spot: a small, self-contained function that is called
often, does arithmetic in a loop, and touches nothing outside itself.

This tool does the two halves of that job:

1. **Static triage** (`scan`): read Python source, classify every function as a
   Rust candidate or not, and say *why*. It is a filter, not an oracle — it can
   tell you a function is pure and loop-heavy; it cannot tell you it is slow.
2. **Measurement** (`time`): run a function for real and report timings, so the
   ranking is evidence rather than a guess.

Static analysis alone must never decide a performance change. That is the
mistake this repository has a catalogue for: believing a plausible story instead
of measuring. The static pass narrows the field; only timings pick the winner.

Usage
-----
    python tools/rust_port_candidates.py scan path/to/package           # ranked report
    python tools/rust_port_candidates.py scan path/to/package --json out.json
    python tools/rust_port_candidates.py time --module mypkg.fast --func work --args 1,2

Exit codes: 0 report produced, 2 nothing could be read.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Calls that make a function unsuitable: they need the interpreter, the OS, a
# GUI event loop, or a library that Rust would have to reimplement.
_IO_MODULES = {"open", "input", "print", "requests", "subprocess", "socket", "urllib",
               "http", "sqlite3", "shutil", "os", "sys", "tempfile", "logging",
               "asyncio", "threading", "multiprocessing", "time", "datetime"}
_DYNAMIC_CALLS = {"eval", "exec", "compile", "getattr", "setattr", "delattr",
                  "globals", "locals", "vars", "__import__"}
_GUI_HINTS = {"PyQt6", "PyQt5", "PySide6", "tkinter", "QApplication", "QWidget",
              "QPainter", "QTimer", "QObject", "pyautogui", "pyperclip", "mss",
              "sounddevice", "cv2", "numpy", "PIL"}

# Cost weights, deliberately simple and stated here so they can be argued with.
_WEIGHT_LOOP = 6.0
_WEIGHT_NESTED_LOOP = 12.0  # a loop inside a loop is where the time goes
_WEIGHT_ARITH = 0.5
_WEIGHT_CALL_SITE = 2.0  # being called from many places hints at frequency


@dataclass
class FunctionReport:
    path: str
    name: str
    lineno: int
    lines: int
    loops: int
    max_loop_depth: int
    arithmetic: int
    call_sites: int
    blockers: list[str] = field(default_factory=list)
    score: float = 0.0
    verdict: str = "leave"

    def hard_blockers(self) -> list[str]:
        return [b for b in self.blockers
                if b.startswith(("gui:", "dynamic:", "async", "generator"))]

    def to_dict(self) -> dict:
        return {
            "path": self.path, "name": self.name, "lineno": self.lineno,
            "lines": self.lines, "loops": self.loops,
            "max_loop_depth": self.max_loop_depth, "arithmetic": self.arithmetic,
            "call_sites": self.call_sites, "blockers": self.blockers,
            "score": round(self.score, 1), "verdict": self.verdict,
        }


def _dotted(node: ast.AST) -> str:
    """Best-effort dotted name for a call target: ``os.path.join`` -> ``os.path.join``."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _blockers(node: ast.AST) -> list[str]:
    """Everything in this function that makes a Rust port a rewrite, not a port."""
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            target = _dotted(child.func)
            head = target.split(".")[0]
            if target in _DYNAMIC_CALLS or head in _DYNAMIC_CALLS:
                found.add(f"dynamic:{target}")
            elif head in _IO_MODULES:
                found.add(f"io:{target}")
            elif head in _GUI_HINTS or target in _GUI_HINTS:
                found.add(f"gui:{target}")
            else:
                # Qt paint calls arrive as ``painter.drawPoint(...)``: the GUI
                # library name is on the receiver, not the function, so a name
                # list alone would let every repaint loop through.
                receiver = target.rsplit(".", 1)[0] if "." in target else ""
                if _looks_like_gui(receiver):
                    found.add(f"gui:{target}")
        elif isinstance(child, (ast.Yield, ast.YieldFrom)):
            found.add("generator")
        elif isinstance(child, (ast.Await, ast.AsyncFor, ast.AsyncWith)):
            found.add("async")
        elif isinstance(child, ast.Global):
            found.add("global-state")
        elif isinstance(child, (ast.Try,)):
            found.add("exception-control-flow")
        elif isinstance(child, ast.Starred):
            found.add("star-args")
    return sorted(found)


_GUI_RECEIVER_HINTS = ("painter", "widget", "window", "screen", "canvas", "hud",
                       "overlay", "layer", "dialog", "menu", "hud_")


def _looks_like_gui(receiver: str) -> bool:
    """Guess from the receiver name, e.g. ``painter``, ``self.canvas``."""
    if not receiver:
        return False
    tail = receiver.rsplit(".", 1)[-1].lower()
    return any(hint in tail for hint in _GUI_RECEIVER_HINTS)


def _loop_depth(node: ast.AST) -> tuple[int, int]:
    """Return ``(loop count, deepest nesting)`` for a subtree."""
    count = 0
    deepest = 0

    def walk(current: ast.AST, depth: int) -> None:
        nonlocal count, deepest
        for child in ast.iter_child_nodes(current):
            if isinstance(child, (ast.For, ast.While, ast.AsyncFor)):
                count += 1
                deepest = max(deepest, depth + 1)
                walk(child, depth + 1)
            else:
                walk(child, depth)

    walk(node, 0)
    return count, deepest


def _arithmetic(node: ast.AST) -> int:
    return sum(1 for child in ast.walk(node)
               if isinstance(child, (ast.BinOp, ast.AugAssign, ast.Compare)))


def _call_index(trees: dict[Path, ast.Module]) -> Counter[str]:
    """Count call sites once per name for the whole tree.

    Doing this per function was O(functions x files) and took two minutes on a
    900-function package. Frequency is an input to a ranking, not something worth
    two minutes.
    """
    index: Counter[str] = Counter()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                target = _dotted(node.func)
                if target:
                    index[target.rsplit(".", 1)[-1]] += 1
    return index


def _verdict(report: FunctionReport) -> None:
    hard = report.hard_blockers()
    if hard:
        report.verdict = "leave"  # needs the interpreter, a GUI or an event loop
        return
    if report.loops == 0:
        report.verdict = "leave"  # nothing to gain; call overhead would dominate
        return
    if any(b.startswith("io:") for b in report.blockers):
        report.verdict = "measure"  # maybe, but the I/O usually dominates
        return
    report.verdict = "port" if report.score >= 20 else "measure"


def analyse_file(path: Path, calls: Counter[str]) -> list[FunctionReport]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return []

    reports: list[FunctionReport] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        loops, depth = _loop_depth(node)
        blockers = _blockers(node)
        if isinstance(node, ast.AsyncFunctionDef):
            blockers.append("async")
        report = FunctionReport(
            path=str(path), name=node.name, lineno=node.lineno,
            lines=(node.end_lineno or node.lineno) - node.lineno + 1,
            loops=loops, max_loop_depth=depth, arithmetic=_arithmetic(node),
            call_sites=calls.get(node.name, 0), blockers=sorted(set(blockers)),
        )
        report.score = (
            _WEIGHT_LOOP * loops
            + _WEIGHT_NESTED_LOOP * max(0, depth - 1)
            + _WEIGHT_ARITH * report.arithmetic
            + _WEIGHT_CALL_SITE * min(report.call_sites, 10)
        )
        _verdict(report)
        reports.append(report)
    return reports


def scan(root: Path, *, min_lines: int = 5) -> list[FunctionReport]:
    """Analyse every ``.py`` file under ``root`` and return ranked candidates."""
    files = sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)
    trees: dict[Path, ast.Module] = {}
    for path in files:
        try:
            trees[path] = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
    calls = _call_index(trees)
    reports: list[FunctionReport] = []
    for path in files:
        reports.extend(r for r in analyse_file(path, calls) if r.lines >= min_lines)
    return sorted(reports, key=lambda r: (-r.score, r.name))


def render(reports: list[FunctionReport], root: Path, *, limit: int = 25) -> str:
    ports = [r for r in reports if r.verdict == "port"]
    measure = [r for r in reports if r.verdict == "measure"]
    lines = [
        "# Rust port candidates (static triage)",
        "",
        f"Scanned: {root}",
        f"Functions: {len(reports)}  ·  port: {len(ports)}  ·  measure first: {len(measure)}",
        "",
        "**This is a filter, not a measurement.** A high score means *worth timing*, "
        "not *worth rewriting*. Run `time` on the top few before writing any Rust.",
        "",
        "| score | function | loops (depth) | arith | call sites | verdict | blockers |",
        "| ---: | --- | --- | ---: | ---: | --- | --- |",
    ]
    for report in reports[:limit]:
        # A "!" marks a blocker that cannot be ported around: a GUI, a dynamic
        # lookup, an event loop. The rest are costs, not walls.
        marks = [("! " if b in report.hard_blockers() else "") + b
                 for b in report.blockers]
        blockers = ", ".join(marks) or "—"
        if len(blockers) > 60:
            blockers = blockers[:57] + "…"
        lines.append(
            f"| {report.score:.0f} | `{report.path}:{report.lineno}` `{report.name}` "
            f"| {report.loops} ({report.max_loop_depth}) | {report.arithmetic} "
            f"| {report.call_sites} | {report.verdict} | {blockers} |"
        )
    if not reports:
        lines.append("| — | nothing found | | | | | |")
    lines += [
        "",
        "## How to read the verdicts",
        "",
        "- `port` — pure, loop-heavy, no interpreter dependency. The realistic candidates.",
        "- `measure` — possibly worth it, but something (I/O, low score) may dominate.",
        "- `leave` — needs the interpreter, a GUI, an event loop, or has no loops to speed up.",
        "",
        "A blocker marked `!` cannot be ported around (a GUI call, a dynamic lookup, "
        "an event loop). Unmarked blockers are costs, not walls: `exception-control-flow` "
        "becomes Rust's `Result`, `io:` often means the I/O dominates anyway.",
        "",
        "## After triage",
        "",
        "1. Time the top candidates: `time --module pkg.mod --func name --args ...`.",
        "2. Port only what the clock picks, one function at a time.",
        "3. Keep the Python version and compare outputs on real inputs; a port that",
        "   is faster but differs is not a port, it is a bug.",
    ]
    return "\n".join(lines) + "\n"


def _time_function(module: str, func: str, args: list[str], repeats: int) -> dict:
    """Run a function for real and report timings. Never guesses."""
    import importlib
    import statistics
    import timeit

    target = getattr(importlib.import_module(module), func)
    parsed = []
    for raw in args:
        try:
            parsed.append(int(raw))
        except ValueError:
            try:
                parsed.append(float(raw))
            except ValueError:
                parsed.append(raw)
    samples = timeit.repeat(lambda: target(*parsed), repeat=repeats, number=1)
    return {
        "module": module, "function": func, "args": parsed,
        "repeats": repeats,
        "min_seconds": min(samples),
        "median_seconds": statistics.median(samples),
        "max_seconds": max(samples),
        "samples": samples,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Find Python functions worth moving to Rust, and time them")
    sub = parser.add_subparsers(dest="command", required=True)

    scan_cmd = sub.add_parser("scan", help="rank functions by portability and loop weight")
    scan_cmd.add_argument("root")
    scan_cmd.add_argument("--json", default=None)
    scan_cmd.add_argument("--min-lines", type=int, default=5)
    scan_cmd.add_argument("--limit", type=int, default=25)

    time_cmd = sub.add_parser("time", help="measure a function's real runtime")
    time_cmd.add_argument("--module", required=True)
    time_cmd.add_argument("--func", required=True)
    time_cmd.add_argument("--args", default="")
    time_cmd.add_argument("--repeats", type=int, default=5)

    args = parser.parse_args(argv)
    if args.command == "scan":
        root = Path(args.root).expanduser()
        if not root.is_dir():
            print(f"not a directory: {root}", file=sys.stderr)
            return 2
        reports = scan(root, min_lines=args.min_lines)
        print(render(reports, root, limit=args.limit))
        if args.json:
            dest = Path(args.json).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps([r.to_dict() for r in reports], indent=2) + "\n",
                            encoding="utf-8")
            print(f"JSON written to {dest}")
        return 0

    values = [a for a in args.args.split(",") if a] if args.args else []
    try:
        result = _time_function(args.module, args.func, values, args.repeats)
    except Exception as exc:  # noqa: BLE001 - report, do not crash
        print(f"could not time {args.module}.{args.func}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

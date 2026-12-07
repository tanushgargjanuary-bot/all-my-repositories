"""meta_tools -- self-healing bug detection and auto-fix system.

Modules:
    bug_scanner     -- static analysis scanner for Rust and Python
    bug_fixer       -- applies automated fixes for detected issues
    heal_orchestrator -- coordinates scan -> fix -> verify cycles
    test_generator  -- auto-generates test stubs from source
    security_scanner -- finds security vulnerabilities
    perf_profiler   -- finds performance anti-patterns
    doc_generator   -- auto-generates markdown documentation
"""

from .bug_scanner import scan_path, BugReport, BugFinding
from .bug_fixer import apply_fixes, FixResult, rollback
from .heal_orchestrator import run_cycle, HealReport
from .test_generator import generate_tests
from .security_scanner import scan_path as security_scan
from .perf_profiler import scan_path as perf_scan
from .doc_generator import generate_docs

__all__ = [
    "scan_path", "BugReport", "BugFinding",
    "apply_fixes", "FixResult", "rollback",
    "run_cycle", "HealReport",
    "generate_tests", "security_scan", "perf_scan", "generate_docs",
]

"""meta_tools -- self-healing bug detection and auto-fix system.

Modules:
    bug_scanner   -- static analysis scanner for Rust and Python source
    bug_fixer     -- applies automated fixes for detected issues
    heal_orchestrator -- coordinates scan -> fix -> verify cycles

Usage:
    python3 -m meta_tools.bug_scanner --path crates/ultron-core/src/
    python3 -m meta_tools.bug_fixer --scan-report report.json --apply
"""

from .bug_scanner import scan_path, BugReport, BugFinding
from .bug_fixer import apply_fixes, FixResult

__all__ = ["scan_path", "BugReport", "BugFinding", "apply_fixes", "FixResult"]

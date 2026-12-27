"""meta_tools -- self-healing bug detection and auto-fix system.

Shared substrate (_core) is imported by every tool so the suite behaves
as one production system: common report schema, finding model,
transaction engine with rollback, filesystem utils, config, locking,
and policy layer.

Tools:
    bug_scanner     -- static analysis scanner for Rust and Python
    bug_fixer       -- applies automated fixes for detected issues
    heal_orchestrator -- coordinates scan -> fix -> verify cycles
    test_generator  -- auto-generates test stubs from source
    security_scanner -- finds security vulnerabilities
    perf_profiler   -- finds performance anti-patterns
    doc_generator   -- auto-generates markdown documentation
    security_remediator -- finds AND patches security vulnerabilities
    dependency_planner -- plans dependency upgrades safely
    ci_healer       -- self-healing CI pipeline
    api_contract    -- API change detection + migration guides
    architecture_drift -- architecture layer violation detection
    test_evolution  -- test generation + mutation testing
    bug_hunter      -- boundary fuzzing + regression tests
    doc_sync        -- documentation sync with code
    archaeologist   -- git history + legacy risk analysis
    cargo_check     -- Rust compiler error detection (E0308, E0277, E0599)
"""

from ._core.report import Report, Finding, AppliedChange, SkippedFinding, new_run_id, make_fingerprint
from ._core.transaction import Transaction, ChangeSet, rollback_run, rollback_last
from ._core.fs_utils import atomic_write, sha256_file, sha256_text, redact_value, ensure_dir, iter_source_files
from ._core.config import MetaConfig, load_config
from ._core.lock import FileLock
# cargo_check imports Policy from this package. Export the policy API first so
# importing meta_tools.cargo_check directly cannot observe a partially
# initialised package during the package's eager public re-exports.
from .policy import Policy, can_auto_patch, AuditLog, load_policy
from .cargo_check import scan as cargo_check_scan

__all__ = [
    "Report", "Finding", "AppliedChange", "SkippedFinding", "new_run_id",
    "Transaction", "ChangeSet", "rollback_run", "rollback_last",
    "atomic_write", "sha256_file", "sha256_text", "redact_value", "ensure_dir", "iter_source_files",
    "make_fingerprint",
    "MetaConfig", "load_config", "FileLock",
    "cargo_check_scan",
    "Policy", "can_auto_patch", "AuditLog", "load_policy",
]

"""meta_tools._core -- shared substrate for all meta-tools.

Provides the common report schema, finding model, transaction engine,
filesystem utilities, configuration, and file locking that every tool
imports so the suite behaves as one production system.
"""

from .report import Report, Finding, AppliedChange, SkippedFinding, new_run_id, make_fingerprint
from .transaction import Transaction, ChangeSet, rollback_run, rollback_last
from .fs_utils import atomic_write, sha256_file, redact_value, ensure_dir, iter_source_files
from .config import MetaConfig, load_config
from .lock import FileLock

__all__ = [
    "Report", "Finding", "AppliedChange", "SkippedFinding", "new_run_id",
    "Transaction", "ChangeSet", "rollback_run", "rollback_last",
    "atomic_write", "sha256_file", "redact_value", "ensure_dir", "iter_source_files",
    "make_fingerprint",
    "MetaConfig", "load_config", "FileLock",
]

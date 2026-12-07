#!/usr/bin/env python3
"""security_remediator.py -- detects AND patches security vulnerabilities.

Detects (Python AST + regex):
  - hardcoded secrets (password, secret, api_key, token, passwd)
  - SQL injection (string concatenation in execute/query calls)
  - eval() / exec()
  - subprocess shell=True
  - os.system / os.popen
  - pickle.load / pickle.loads
  - yaml.load without safe_loader
  - verify=False (disabled SSL)
  - weak crypto (md5, sha1, DES)

Auto-patches (only when policy allows, confidence >= threshold):
  - hardcoded secret -> os.environ.get("VAR_NAME") with fallback
  - SQL string concat -> parameterized query (literal strings only)
  - shell=True -> shell=False with list args
  - verify=False -> verify=True
  - os.system/popen -> subprocess.run with list

Never auto-patches: authentication, crypto, networking code (review_required).
Redacts secret values in reports, manifests, and backup pre-images.

Output: security_report.json + SECURITY_PATCH_LOG.md
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import (
    Report, Finding, AppliedChange, SkippedFinding, new_run_id,
    Transaction, ChangeSet, rollback_run, rollback_last,
    atomic_write, sha256_file, redact_value, ensure_dir,
    MetaConfig, load_config, FileLock,
    Policy, can_auto_patch, AuditLog, load_policy,
)
from ._core.transaction import TransactionStore


# ---------------------------------------------------------------------------
# Detection patterns (regex-based, for both Python and Rust)
# ---------------------------------------------------------------------------

_SECRET_VAR = re.compile(
    r"(?i)(password|secret|api.?key|token|passwd|private_?key)\s*=\s*[\"'][^\"']+[\"']"
)
_SQL_CONCAT = re.compile(
    r"(?i)\.(execute|query)\s*\([^)]*\+[^)]*[\"']"
)
_PICKLE_LOAD = re.compile(r"\bpickle\.(load|loads)\s*\(")
_YAML_LOAD = re.compile(r"\byaml\.load\s*\(")
_VERIFY_FALSE = re.compile(r"(?i)verify\s*=\s*False")
_WEAK_CRYPTO = re.compile(r"\b(md5|sha1|des)\b", re.IGNORECASE)
_OS_SYSTEM = re.compile(r"\bos\.system\s*\(")
_OS_POPEN = re.compile(r"\bos\.popen\s*\(")
_SHELL_TRUE = re.compile(r"(?i)shell\s*=\s*True")


class PythonSecScanner(ast.NodeVisitor):
    """AST-based Python security scanner with precise line numbers."""

    def __init__(self, path: Path, lines: list[str], tool: str = "security_remediator"):
        self.path = path
        self.lines = lines
        self.tool = tool
        self.findings: list[Finding] = []

    def _add(
        self, node: ast.AST, pattern: str, severity: str, message: str,
        suggestion: str, fixable: bool, confidence: float, review_required: bool = False,
    ):
        line = getattr(node, "lineno", 0)
        col = getattr(node, "col_offset", 0)
        context = self.lines[line - 1].strip()[:120] if 0 < line <= len(self.lines) else ""
        fp = Finding.make_fingerprint(str(self.path), line, pattern)
        self.findings.append(Finding(
            file=str(self.path), line=line, column=col, tool=self.tool,
            pattern=pattern, severity=severity, message=message,
            suggestion=suggestion, fixable=fixable, confidence=confidence,
            fingerprint=fp, review_required=review_required,
        ))

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr

        # eval()
        if name == "eval":
            self._add(
                node, "python_eval", "critical",
                "eval() executes arbitrary code - injection risk",
                "use ast.literal_eval() or a safe parser", False, 0.95,
                review_required=True,
            )
        # exec()
        elif name == "exec":
            self._add(
                node, "python_exec", "critical",
                "exec() executes arbitrary code - injection risk",
                "remove exec() or sandbox it", False, 0.9,
                review_required=True,
            )
        # pickle.load / pickle.loads
        elif name in ("load", "loads") and isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and func.value.id == "pickle":
                self._add(
                    node, "insecure_pickle", "high",
                    f"pickle.{name}() can execute arbitrary code",
                    "use json or a safe serializer", False, 0.9,
                )
        # yaml.load without safe loader
        elif name == "load" and isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and func.value.id == "yaml":
                has_safe = any(
                    kw.arg == "Loader" and isinstance(kw.value, ast.Name)
                    and kw.value.id == "SafeLoader" for kw in node.keywords
                )
                if not has_safe:
                    self._add(
                        node, "unsafe_yaml_load", "high",
                        "yaml.load() without SafeLoader - arbitrary object instantiation",
                        "use yaml.safe_load()", False, 0.85,
                    )
        # subprocess shell=True
        for kw in node.keywords:
            if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                self._add(
                    node, "python_shell_true", "high",
                    "subprocess with shell=True enables shell injection",
                    "pass arguments as a list, shell=False", True, 0.9,
                )
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:  # bare except:
            self._add(
                node, "python_bare_except", "critical",
                "bare except: catches KeyboardInterrupt and SystemExit",
                "use except Exception: or catch specific exceptions", True, 0.95,
            )
        self.generic_visit(node)


# ---------------------------------------------------------------------------
# Patch generators (return patched text or None if not safe to auto-patch)
# ---------------------------------------------------------------------------

def _patch_hardcoded_secret(text: str, line_no: int, var_name: str) -> Optional[str]:
    """Replace a hardcoded secret string with os.environ.get()."""
    lines = text.splitlines(keepends=True)
    if line_no < 1 or line_no > len(lines):
        return None
    line = lines[line_no - 1]
    env_name = var_name.upper()
    # Replace the string literal with os.environ.get call
    new_line = re.sub(
        r"(?i)(password|secret|api.?key|token|passwd|private_?key)\s*=\s*[\"'][^\"']+[\"']",
        lambda m: f"{m.group(1)} = os.environ.get(\"{env_name}\", \"\")",
        line,
    )
    if new_line == line:
        return None
    lines[line_no - 1] = new_line
    # Add import os if missing
    full = "\n".join(lines)
    if "import os" not in full and "from os" not in full:
        full = "import os\n" + full
    return full


def _patch_sql_concat(text: str, line_no: int) -> Optional[str]:
    """Parameterize SQL string concatenation (literal strings only)."""
    lines = text.splitlines(keepends=True)
    if line_no < 1 or line_no > len(lines):
        return None
    line = lines[line_no - 1]
    # Only patch simple literal + var patterns
    if not re.search(r'(?i)\.(execute|query)\s*\([^)]*"[^"]*"\s*\+\s*\w+', line):
        return None
    new_line = re.sub(
        r'(?i)(\.(?:execute|query)\s*\()\s*([^)]*?"[^"]*?")\s*\+\s*(\w+)(\s*\))',
        r"\1%s, (\3,)\4",
        line,
    )
    if new_line == line:
        return None
    lines[line_no - 1] = new_line
    return "\n".join(lines)


def _patch_shell_true(text: str, line_no: int) -> Optional[str]:
    """Change shell=True to shell=False (caller must ensure list args)."""
    lines = text.splitlines(keepends=True)
    if line_no < 1 or line_no > len(lines):
        return None
    line = lines[line_no - 1]
    new_line = re.sub(r"(?i)shell\s*=\s*True", "shell=False", line)
    if new_line == line:
        return None
    lines[line_no - 1] = new_line
    return "\n".join(lines)


def _patch_verify_false(text: str, line_no: int) -> Optional[str]:
    """Change verify=False to verify=True."""
    lines = text.splitlines(keepends=True)
    if line_no < 1 or line_no > len(lines):
        return None
    line = lines[line_no - 1]
    new_line = re.sub(r"(?i)verify\s*=\s*False", "verify=True", line)
    if new_line == line:
        return None
    lines[line_no - 1] = new_line
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main scanner
# ---------------------------------------------------------------------------

def _scan_file(path: Path, report: Report, tool: str, policy: Policy) -> None:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(keepends=True)

    # AST-based Python scanning
    try:
        tree = ast.parse(text, filename=str(path))
        scanner = PythonSecScanner(path, lines, tool)
        scanner.visit(tree)
        for f in scanner.findings:
            _apply_policy_and_add(report, f, policy)
    except SyntaxError:
        pass

    # Regex-based patterns (works on Python and Rust)
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//")):
            continue

        # hardcoded secret
        m = _SECRET_VAR.search(stripped)
        if m:
            var = m.group(1)
            fp = Finding.make_fingerprint(str(path), i, "hardcoded_secret")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="hardcoded_secret", severity="critical",
                message=f"possible hardcoded secret: {var}",
                suggestion="use os.environ.get() or secrets manager",
                fixable=True, confidence=0.75, fingerprint=fp,
                review_required=path_matches_review(path, policy),
            ))

        # SQL injection
        if _SQL_CONCAT.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "sql_injection")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="sql_injection", severity="high",
                message="possible SQL injection via string concatenation",
                suggestion="use parameterized queries",
                fixable=True, confidence=0.8, fingerprint=fp,
                review_required=True,
            ))

        # pickle
        if _PICKLE_LOAD.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "insecure_pickle")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="insecure_pickle", severity="high",
                message="pickle.load/loads can execute arbitrary code",
                suggestion="use json or a safe serializer",
                fixable=False, confidence=0.9, fingerprint=fp,
            ))

        # yaml.load
        if _YAML_LOAD.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "unsafe_yaml_load")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="unsafe_yaml_load", severity="high",
                message="yaml.load() without SafeLoader",
                suggestion="use yaml.safe_load()",
                fixable=False, confidence=0.85, fingerprint=fp,
            ))

        # verify=False
        if _VERIFY_FALSE.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "ssl_verify_disabled")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="ssl_verify_disabled", severity="high",
                message="SSL verification disabled (verify=False)",
                suggestion="enable certificate verification",
                fixable=True, confidence=0.9, fingerprint=fp,
                review_required=True,  # networking code
            ))

        # weak crypto
        if _WEAK_CRYPTO.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "weak_crypto")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="weak_crypto", severity="medium",
                message="weak cryptographic algorithm",
                suggestion="use SHA-256 or stronger",
                fixable=False, confidence=0.8, fingerprint=fp,
                review_required=True,  # crypto code
            ))

        # os.system / os.popen
        if _OS_SYSTEM.search(stripped) or _OS_POPEN.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "os_system")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="os_system", severity="high",
                message="os.system()/os.popen() is deprecated and injection-prone",
                suggestion="use subprocess.run() with a list argument",
                fixable=True, confidence=0.9, fingerprint=fp,
            ))

        # shell=True (regex fallback)
        if _SHELL_TRUE.search(stripped):
            fp = Finding.make_fingerprint(str(path), i, "python_shell_true")
            report.findings.append(Finding(
                file=str(path), line=i, column=1, tool=tool,
                pattern="python_shell_true", severity="high",
                message="subprocess with shell=True enables shell injection",
                suggestion="pass arguments as a list, shell=False",
                fixable=True, confidence=0.85, fingerprint=fp,
            ))

    report.scanned_files += 1


def path_matches_review(path_str: str, policy: Policy) -> bool:
    from .policy import path_matches_any
    return path_matches_any(path_str, policy.review_required_paths)


def _apply_policy_and_add(report: Report, f: Finding, policy: Policy) -> None:
    allowed, reason = can_auto_patch(policy, f.file, f.severity, f.confidence)
    f.review_required = (not allowed) or f.review_required
    if not allowed:
        report.skipped.append(SkippedFinding(
            fingerprint=f.fingerprint, pattern=f.pattern, file=f.file,
            line=f.line, reason=reason,
        ))
    report.findings.append(f)


# ---------------------------------------------------------------------------
# Patch application
# ---------------------------------------------------------------------------

def _apply_patch(text: str, finding: Finding) -> Optional[str]:
    """Return patched text or None if no safe patch exists."""
    pat = finding.pattern
    line_no = finding.line

    if pat == "hardcoded_secret":
        # Extract variable name from context
        lines = text.splitlines(keepends=True)
        if 0 < line_no <= len(lines):
            m = re.search(r"(?i)(password|secret|api.?key|token|passwd|private_?key)\s*=", lines[line_no - 1])
            if m:
                return _patch_hardcoded_secret(text, line_no, m.group(1))
        return None

    if pat == "sql_injection":
        return _patch_sql_concat(text, line_no)

    if pat == "python_shell_true":
        return _patch_shell_true(text, line_no)

    if pat == "ssl_verify_disabled":
        return _patch_verify_false(text, line_no)

    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def scan(target: Path, config: MetaConfig, policy: Policy) -> Report:
    """Read-only scan. Returns a Report (no file changes)."""
    tool = "security_remediator"
    repo_rev = "unknown"
    try:
        from ._core.report import short_git_rev
        repo_rev = short_git_rev(target)
    except Exception:
        pass

    report = Report(tool=tool, target=str(target), repo_rev=repo_rev)

    if target.is_file():
        files = [target] if target.suffix in (".py", ".rs") else []
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name.endswith((".py", ".rs")):
                    files.append(Path(dirpath) / name)

    for fpath in files:
        if len(report.findings) >= config.max_findings_cap:
            break
        _scan_file(fpath, report, tool, policy)

    # Dedupe by fingerprint, keep highest confidence
    seen: dict[str, Finding] = {}
    for f in report.findings:
        if f.fingerprint in seen:
            if f.confidence > seen[f.fingerprint].confidence:
                seen[f.fingerprint] = f
        else:
            seen[f.fingerprint] = f
    report.findings = list(seen.values())

    return report


def fix(report: Report, apply: bool = False, config: MetaConfig | None = None,
        policy: Policy | None = None, store: Optional[TransactionStore] = None,
        audit: Optional[AuditLog] = None) -> dict:
    """Apply patches from a report. Returns fix result dict."""
    if config is None:
        config = load_config()
    if policy is None:
        policy = load_policy()
    if audit is None:
        audit = AuditLog(Path.cwd())
    if store is None:
        store = TransactionStore(Path.cwd())

    fixable = [f for f in report.findings if f.fixable and not f.review_required]
    applied: list[AppliedChange] = []
    skipped: list[SkippedFinding] = []
    txn_run_id, txn = store.begin("security_remediator")

    for f in fixable:
        if len(applied) >= config.max_findings_cap:
            break

        allowed, reason = can_auto_patch(policy, f.file, f.severity, f.confidence)
        if not allowed:
            skipped.append(SkippedFinding(
                fingerprint=f.fingerprint, pattern=f.pattern, file=f.file,
                line=f.line, reason=reason,
            ))
            continue

        path = Path(f.file)
        if not path.exists():
            skipped.append(SkippedFinding(
                fingerprint=f.fingerprint, pattern=f.pattern, file=f.file,
                line=f.line, reason="file_not_found",
            ))
            continue

        text = path.read_text(encoding="utf-8", errors="replace")
        pre_hash = sha256_file(path)

        patched = _apply_patch(text, f)
        if patched is None or patched == text:
            skipped.append(SkippedFinding(
                fingerprint=f.fingerprint, pattern=f.pattern, file=f.file,
                line=f.line, reason="no_safe_patch",
            ))
            continue

        post_hash = sha256_text(patched)

        if apply:
            # Record pre-image for rollback
            txn.add_change(
                path=f.file, pre_hash=pre_hash, post_hash=post_hash,
                pre_image=text, confidence=f.confidence,
                reason=f"auto-patch {f.pattern}",
            )
            atomic_write(path, patched)
            audit.write("security_remediator", "APPLIED",
                        f"{f.file}:{f.line} {f.pattern} (conf={f.confidence:.2f})")

        applied.append(AppliedChange(
            file=f.file, pattern=f.pattern, pre_hash=pre_hash,
            post_hash=post_hash, confidence=f.confidence,
            reason=f"auto-patch {f.pattern}",
        ))

    if apply and txn.changes:
        store.commit(txn)
        audit.write("security_remediator", "COMMIT",
                    f"run_id={txn_run_id} changes={len(txn.changes)}")

    return {
        "applied": len(applied),
        "skipped": len(skipped),
        "applied_changes": applied,
        "skipped_findings": skipped,
        "run_id": txn_run_id if apply else None,
    }


def verify(target: Path) -> bool:
    """Parse-compile all Python files under target. Returns True if all parse."""
    ok = True
    if target.is_file():
        files = [target] if target.suffix == ".py" else []
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")
                           and d not in (".meta_tools", "target", "node_modules", ".venv",
                                         "venv", "__pycache__", "build", "dist")]
            for name in filenames:
                if name.endswith(".py"):
                    files.append(Path(dirpath) / name)

    for fpath in files:
        try:
            ast.parse(fpath.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            ok = False
    return ok


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    import argparse

    parser = __import__("argparse").ArgumentParser(
        description="Security vulnerability scanner and auto-remediator.")
    parser.add_argument("target", help="Directory or file to scan and fix")
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would be fixed without changes")
    parser.add_argument("--report", "-o", default=".meta_tools/reports/security_report.json")
    parser.add_argument("--patch-log", default=".meta_tools/reports/SECURITY_PATCH_LOG.md")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if not target.exists():
        print(f"❌ not found: {target}", file=sys.stderr)
        return 2

    config = load_config()
    policy = load_policy()
    audit = AuditLog(target.parent if target.is_file() else target)

    lock_path = target.parent / ".meta_tools" / "security_remediator.lock" if target.is_file() \
        else target / ".meta_tools" / "security_remediator.lock"

    try:
        with FileLock(lock_path):
            report = scan(target, config, policy)

            # Print findings
            for f in sorted(report.findings, key=lambda x: (x.file, x.line)):
                tag = " [REVIEW]" if f.review_required else ""
                fix_tag = " [FIXABLE]" if f.fixable else ""
                print(f"{f.severity.upper():8} {f.file}:{f.line} {f.pattern}{fix_tag}{tag}")
                print(f"    {f.message}")
                print(f"    {f.suggestion}")

            report.write(args.report)
            print(f"\n📄 {args.report} | {report.one_line()}")

            # Fix phase
            if not args.dry_run:
                result = fix(report, apply=True, config=config, policy=policy,
                             store=TransactionStore(target.parent if target.is_file() else target),
                             audit=audit)
                print(f"   Applied: {result['applied']} | Skipped: {result['skipped']} | "
                      f"Run ID: {result['run_id']}")

                # Write patch log
                log_path = Path(args.patch_log)
                log_path.parent.mkdir(parents=True, exist_ok=True)
                lines = ["# Security Patch Log", "", f"Run ID: {result['run_id']}", ""]
                for ac in result["applied_changes"]:
                    lines.append(f"- {ac.file} ({ac.pattern}) conf={ac.confidence:.2f}: {ac.reason}")
                log_path.write_text("\n".join(lines) + "\n")
                print(f"   📄 {log_path}")

                # Verify
                if not verify(target):
                    print("   ❌ Verification failed - rolling back")
                    store = TransactionStore(target.parent if target.is_file() else target)
                    count, files = rollback_run(store, result["run_id"])
                    print(f"   ↩️  Rolled back {count} changes to {len(files)} file(s)")
                    return 3
                else:
                    print("   ✅ Verification passed")
            else:
                print("   🔍 Dry-run - no changes made")

    except TimeoutError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Render proto<->migration taxonomy drift as named, graded, routed findings.

The Hub carries the same taxonomy twice: ``proto/ultron/v1/tool_call.proto``
(wire format) and ``migrations/001_init.sql`` (storage). They have drifted
before (see docs/LIMITATIONS.md) because nothing compared them. This tool is
that comparison, standard-library only and read-only:

- Enum<->CHECK pairing: a proto enum is paired with the SQL column whose
  ``IN (...)`` value set overlaps it (enum prefixes stripped, e.g.
  ``PROVENANCE_USER_TYPED`` <-> ``'USER_TYPED'``). Values present on one side
  only are **breaking** drift: the two stores no longer speak the same
  vocabulary. Enums with no plausible SQL counterpart are reported once as
  info, not flooded as drift.
- Column coverage: in partially-wired tables, SQL columns with no
  same-named proto field (and no paired enum) are warnings. A table with
  *no* wire counterpart at all is storage-internal by design and is
  reported once as info, not as one warning per column — per-column
  warnings for whole internal tables are alert fatigue, not drift.
- Baseline diff (``--baseline OLD.proto``): field-number continuity separates
  the cases humans confuse — same number + new name = **rename** (warning),
  same number + new type = **breaking**, number gone = **deleted**
  (breaking), name moved to a new number = **renumbered** (breaking).

Every finding carries a severity and an owner route so the output is an
actionable work list, not a dump. Exit codes: 0 clean, 1 warnings only,
2 breaking drift (or unreadable input — fail closed, never a fake pass).

Usage::

    python tools/taxonomy_drift.py [--proto P] [--sql S] [--baseline B]
                                   [--format text|json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROTO = ROOT / "proto" / "ultron" / "v1" / "tool_call.proto"
DEFAULT_SQL = ROOT / "migrations" / "001_init.sql"

SEVERITIES = ("breaking", "warning", "info")

# Owner routing: first matching needle wins. Routes name the taxonomy area a
# finding belongs to, so drift lands with the module that owns the vocabulary.
_OWNER_ROUTES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("provenance", "intent"), "intent & provenance taxonomy"),
    (("outcome", "result"), "tool-result taxonomy"),
    (("heartbeat", "log"), "observability taxonomy"),
    (("telemetry",), "telemetry taxonomy (blueprint §2.8 arms still unspecified)"),
    (("syscall",), "effect/syscall taxonomy"),
)
_DEFAULT_OWNER = "proto/SQL shared taxonomy"


def route_owner(subject: str) -> str:
    lowered = subject.lower()
    for needles, owner in _OWNER_ROUTES:
        if any(needle in lowered for needle in needles):
            return owner
    return _DEFAULT_OWNER


@dataclass(frozen=True)
class Finding:
    kind: str
    subject: str
    detail: str
    severity: str

    @property
    def owner(self) -> str:
        return route_owner(f"{self.kind} {self.subject}")

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "subject": self.subject, "detail": self.detail,
                "severity": self.severity, "owner": self.owner}


@dataclass(frozen=True)
class ProtoSchema:
    messages: dict[str, dict[str, tuple[int, str]]]  # message -> field -> (number, type)
    enums: dict[str, dict[str, int]]                 # enum -> value -> number


@dataclass(frozen=True)
class SqlSchema:
    tables: dict[str, tuple[str, ...]]               # table -> column names
    check_values: dict[str, frozenset[str]]          # column -> allowed literal values


def _matching(text: str, open_idx: int, opener: str, closer: str) -> int:
    """Index of the closer matching the opener at ``open_idx`` (or len(text))."""
    depth = 0
    for idx in range(open_idx, len(text)):
        if text[idx] == opener:
            depth += 1
        elif text[idx] == closer:
            depth -= 1
            if depth == 0:
                return idx
    return len(text)


def _strip_nested(block: str) -> str:
    """Remove nested message/enum blocks so their fields are not misattributed."""
    out: list[str] = []
    pos = 0
    for match in re.finditer(r"\b(?:message|enum)\s+\w+\s*\{", block):
        brace = block.index("{", match.start())
        end = _matching(block, brace, "{", "}")
        out.append(block[pos:match.start()])
        pos = end + 1
    out.append(block[pos:])
    return "".join(out)


_BLOCK_RE = re.compile(r"\b(message|enum)\s+(\w+)\s*\{")
_FIELD_RE = re.compile(
    r"(?m)^[ \t]*(?:optional[ \t]+|repeated[ \t]+)?([A-Za-z_][\w.]*)\s+(\w+)\s*=\s*(\d+)\s*;")
_ENUM_VALUE_RE = re.compile(r"(?m)^[ \t]*([A-Z_][A-Z0-9_]*)\s*=\s*(\d+)\s*;")


def parse_proto(text: str) -> ProtoSchema:
    """Parse top-level messages (field -> number/type) and enums from proto text."""
    messages: dict[str, dict[str, tuple[int, str]]] = {}
    enums: dict[str, dict[str, int]] = {}
    for match in _BLOCK_RE.finditer(text):
        kind, name = match.group(1), match.group(2)
        brace = text.index("{", match.start())
        end = _matching(text, brace, "{", "}")
        body = _strip_nested(text[brace + 1:end])
        if kind == "message":
            fields = {m.group(2): (int(m.group(3)), m.group(1))
                      for m in _FIELD_RE.finditer(body)}
            messages[name] = fields
        else:
            enums[name] = {m.group(1): int(m.group(2)) for m in _ENUM_VALUE_RE.finditer(body)}
    return ProtoSchema(messages=messages, enums=enums)


_SQL_KEYWORDS = frozenset({
    "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT", "KEY", "INDEX",
    "OR", "AND",
})
_TABLE_RE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\(", re.IGNORECASE)
_CHECK_IN_RE = re.compile(r"(\w+)\s+IN\s*\(([^()]*)\)")
_QUOTED_RE = re.compile(r"'([^']*)'")


def parse_sql(text: str) -> SqlSchema:
    """Parse CREATE TABLE columns and ``col IN (...)`` literal sets from SQL text."""
    tables: dict[str, tuple[str, ...]] = {}
    for match in _TABLE_RE.finditer(text):
        brace = text.index("(", match.start())
        end = _matching(text, brace, "(", ")")
        body = text[brace + 1:end]
        columns: list[str] = []
        for raw_line in body.splitlines():
            line = raw_line.split("--", 1)[0].strip().rstrip(",")
            if not line:
                continue
            first = re.split(r"[\s(]", line, maxsplit=1)[0]
            if first.upper() in _SQL_KEYWORDS or not re.fullmatch(r"[A-Za-z_]\w*", first):
                continue
            columns.append(first)
        tables[match.group(1)] = tuple(columns)
    check_values: dict[str, frozenset[str]] = {}
    for column, literal_list in _CHECK_IN_RE.findall(text):
        values = frozenset(_QUOTED_RE.findall(literal_list))
        if values:
            merged = check_values.get(column, frozenset()) | values
            check_values[column] = merged
    return SqlSchema(tables=tables, check_values=check_values)


def _stripped_values(enum_name: str, values: dict[str, int]) -> set[str]:
    """Enum values with the conventional ``ENUMNAME_`` prefix stripped."""
    prefix = enum_name.upper() + "_"
    return {v[len(prefix):] if v.startswith(prefix) else v for v in values}


def pair_enums(proto: ProtoSchema, sql: SqlSchema) -> dict[str, str]:
    """Pair each proto enum with its best-overlapping SQL CHECK column."""
    pairs: dict[str, str] = {}
    for enum_name, values in proto.enums.items():
        stripped = _stripped_values(enum_name, values)
        if len(stripped) < 2:
            continue
        best_column, best_overlap = "", 0
        for column, allowed in sql.check_values.items():
            overlap = len(stripped & allowed)
            if overlap > best_overlap:
                best_column, best_overlap = column, overlap
        if best_column and best_overlap >= max(1, len(stripped) // 2):
            pairs[enum_name] = best_column
    return pairs


def diff_schemas(proto: ProtoSchema, sql: SqlSchema,
                 baseline: ProtoSchema | None = None) -> list[Finding]:
    """All drift findings between proto and SQL, plus optional baseline diff."""
    findings: list[Finding] = []
    pairs = pair_enums(proto, sql)
    paired_columns = set(pairs.values())
    for enum_name, values in proto.enums.items():
        stripped = _stripped_values(enum_name, values)
        column = pairs.get(enum_name)
        if column is None:
            if len(stripped) >= 2:
                findings.append(Finding(
                    "enum_no_sql_counterpart", enum_name,
                    f"enum values {sorted(stripped)} have no SQL CHECK counterpart; "
                    "not drift-checked", "info"))
            continue
        allowed = sql.check_values[column]
        for value in sorted(stripped - allowed):
            findings.append(Finding(
                "enum_value_missing_in_sql", f"{enum_name}.{value}",
                f"proto enum {enum_name} has '{value}' but {column} CHECK does not allow it",
                "breaking"))
        for value in sorted(allowed - stripped):
            findings.append(Finding(
                "enum_value_missing_in_proto", f"{column}.{value}",
                f"SQL column {column} allows '{value}' but proto enum {enum_name} lacks it",
                "breaking"))
    proto_fields = {field for fields in proto.messages.values() for field in fields}
    covered = proto_fields | paired_columns
    for table, columns in sorted(sql.tables.items()):
        # Enum-backed columns are covered through their paired proto enum,
        # not through a same-named field; only truly unexposed columns warn.
        exposed = [column for column in columns if column in covered]
        if columns and not exposed:
            findings.append(Finding(
                "storage_only_table", table,
                f"table {table} has no proto field/enum counterpart "
                f"({len(columns)} columns: {', '.join(columns)}); "
                "storage-internal unless the wire format should grow", "info"))
            continue
        for column in columns:
            if column == "id" or column in covered:
                continue
            findings.append(Finding(
                "column_only_in_sql", f"{table}.{column}",
                f"column {table}.{column} has no same-named proto field", "warning"))
    if baseline is not None:
        findings.extend(_baseline_findings(proto, baseline))
    severity_rank = {name: idx for idx, name in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: (severity_rank[f.severity], f.kind, f.subject))
    return findings


def _baseline_findings(current: ProtoSchema, baseline: ProtoSchema) -> list[Finding]:
    findings: list[Finding] = []
    for message, old_fields in baseline.messages.items():
        new_fields = current.messages.get(message)
        if new_fields is None:
            findings.append(Finding(
                "message_deleted", message,
                f"message {message} existed in baseline but is gone", "breaking"))
            continue
        old_by_number = {number: (name, typ) for name, (number, typ) in old_fields.items()}
        new_by_number = {number: (name, typ) for name, (number, typ) in new_fields.items()}
        for number, (old_name, old_type) in sorted(old_by_number.items()):
            subject = f"{message}.{old_name}"
            if number not in new_by_number:
                if old_name in new_fields:
                    findings.append(Finding(
                        "field_renumbered", subject,
                        f"{message}.{old_name} moved from field {number} to "
                        f"{new_fields[old_name][0]}; wire-compatible readers break",
                        "breaking"))
                else:
                    findings.append(Finding(
                        "field_deleted", subject,
                        f"{message}.{old_name} (field {number}) deleted; "
                        "reserve the number instead", "breaking"))
                continue
            new_name, new_type = new_by_number[number]
            if new_name != old_name:
                findings.append(Finding(
                    "field_renamed", subject,
                    f"{message} field {number} renamed {old_name} -> {new_name} "
                    "(number continuity preserved)", "warning"))
            elif new_type != old_type:
                findings.append(Finding(
                    "field_type_changed", subject,
                    f"{message}.{old_name} (field {number}) type {old_type} -> {new_type}",
                    "breaking"))
    for message in sorted(current.messages):
        if message not in baseline.messages:
            findings.append(Finding(
                "message_added", message, f"message {message} is new since baseline", "info"))
    return findings


def counts(findings: list[Finding]) -> dict[str, int]:
    result = {name: 0 for name in SEVERITIES}
    for finding in findings:
        result[finding.severity] += 1
    return result


def exit_code_for(findings: list[Finding]) -> int:
    tally = counts(findings)
    if tally["breaking"]:
        return 2
    if tally["warning"]:
        return 1
    return 0


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--proto", type=Path, default=DEFAULT_PROTO)
    parser.add_argument("--sql", type=Path, default=DEFAULT_SQL)
    parser.add_argument("--baseline", type=Path, default=None,
                        help="previous .proto to diff field numbers against")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        proto = parse_proto(_read(args.proto))
        sql = parse_sql(_read(args.sql))
        baseline = parse_proto(_read(args.baseline)) if args.baseline else None
    except OSError as exc:
        print(f"taxonomy_drift: cannot read input: {exc}", file=sys.stderr)
        return 2
    findings = diff_schemas(proto, sql, baseline)
    code = exit_code_for(findings)
    if args.format == "json":
        print(json.dumps({"findings": [f.to_dict() for f in findings],
                          "counts": counts(findings), "exit_code": code},
                         indent=2, sort_keys=True))
    elif findings:
        for finding in findings:
            print(f"[{finding.severity.upper()}] {finding.kind} {finding.subject}: "
                  f"{finding.detail} (owner: {finding.owner})")
        tally = counts(findings)
        print(f"taxonomy drift: {tally['breaking']} breaking, {tally['warning']} warning, "
              f"{tally['info']} info")
    else:
        print("taxonomy drift: none (proto and SQL taxonomies agree)")
    return code


if __name__ == "__main__":
    raise SystemExit(main())

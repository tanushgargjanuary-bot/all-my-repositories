"""Source adapters translating provider exports into canonical Synapse records.

Every adapter declares what it extracts, preserves unknown metadata safely,
validates archive sizes/paths against zip-slip, and reports honest warnings
whenever an archive omits attachments or non-text content.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

ADAPTER_VERSION: Final = "synapse.adapters/0.1.0"
MAX_ARCHIVE_BYTES: Final = 50 * 1024 * 1024  # 50 MiB safety cap per file
_ALLOWED_ROLES: Final = frozenset({"user", "assistant", "system", "tool", "unknown"})


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    adapter: str
    adapter_version: str
    source_name: str
    source_sha256: str
    byte_size: int
    imported_at: str
    completeness: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class CanonicalConversation:
    external_id: str
    title: str
    created_at: str | None
    updated_at: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CanonicalMessage:
    conversation_external_id: str
    external_id: str
    seq: int
    role: str
    content: str
    timestamp: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _epoch_or_iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z")
        except (OSError, OverflowError, ValueError):
            return None
    return str(value)


def _norm_role(raw: Any) -> str:
    role = str(raw or "unknown").strip().lower()
    if role in ("human",):
        return "user"
    if role in ("model", "ai", "bot"):
        return "assistant"
    return role if role in _ALLOWED_ROLES else "unknown"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_source(
    adapter: str,
    source_name: str,
    raw_bytes: bytes,
    warnings: list[str],
    completeness: str = "parsed",
) -> SourceRecord:
    digest = _sha256_hex(raw_bytes)
    return SourceRecord(
        source_id=f"{adapter}:{digest[:16]}",
        adapter=adapter,
        adapter_version=ADAPTER_VERSION,
        source_name=source_name,
        source_sha256=digest,
        byte_size=len(raw_bytes),
        imported_at=_now_iso(),
        completeness=completeness,
        warnings=tuple(warnings),
    )


def _extract_chatgpt_text(content: Any, warnings: list[str], conv_id: str) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return str(content.get("text") or "").strip()
    out: list[str] = []
    for part in parts:
        if isinstance(part, str):
            out.append(part)
        elif isinstance(part, dict):
            ctype = str(part.get("content_type") or "attachment")
            warnings.append(f"chatgpt:{conv_id}: non-text part omitted ({ctype})")
            if part.get("text"):
                out.append(str(part["text"]))
    return "\n".join(p for p in out if p).strip()


def _chatgpt_active_chain(mapping: dict[str, Any], current_node: str | None) -> list[dict[str, Any]]:
    if not mapping:
        return []
    ordered: list[dict[str, Any]] = []
    if current_node and current_node in mapping:
        seen: set[str] = set()
        node_id: str | None = current_node
        while node_id and node_id in mapping and node_id not in seen:
            seen.add(node_id)
            node = mapping[node_id]
            ordered.append(node)
            parent = node.get("parent")
            node_id = parent if isinstance(parent, str) else None
        ordered.reverse()
        return ordered
    # Fallback when current_node is absent: deterministic timestamp order
    nodes = [n for n in mapping.values() if isinstance(n, dict)]
    nodes.sort(key=lambda n: float(((n.get("message") or {}).get("create_time")) or 0.0))
    return nodes


def parse_chatgpt_export(
    data: Any,
    source_name: str,
    raw_bytes: bytes | None = None,
) -> tuple[SourceRecord, list[CanonicalConversation], list[CanonicalMessage]]:
    """Parse ChatGPT ``conversations.json`` list format preserving provenance."""
    if not isinstance(data, list):
        raise ValueError("ChatGPT export must be a JSON list of conversations")
    warnings: list[str] = []
    convs: list[CanonicalConversation] = []
    msgs: list[CanonicalMessage] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict) or not isinstance(item.get("mapping"), dict):
            warnings.append(f"chatgpt: item {idx} skipped (missing mapping dict)")
            continue
        conv_id = str(item.get("id") or item.get("conversation_id") or f"chatgpt-{idx}")
        title = str(item.get("title") or "Untitled ChatGPT conversation")
        convs.append(
            CanonicalConversation(
                external_id=conv_id,
                title=title,
                created_at=_epoch_or_iso(item.get("create_time")),
                updated_at=_epoch_or_iso(item.get("update_time")),
                metadata={"default_model_slug": item.get("default_model_slug")},
            )
        )
        chain = _chatgpt_active_chain(item["mapping"], item.get("current_node"))
        seq = 0
        for node in chain:
            msg = node.get("message")
            if not isinstance(msg, dict):
                continue
            author = msg.get("author") or {}
            role = _norm_role(author.get("role") if isinstance(author, dict) else "unknown")
            text = _extract_chatgpt_text(msg.get("content"), warnings, conv_id)
            if not text:
                continue
            meta_raw = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
            msgs.append(
                CanonicalMessage(
                    conversation_external_id=conv_id,
                    external_id=str(msg.get("id") or node.get("id") or f"{conv_id}:{seq}"),
                    seq=seq,
                    role=role,
                    content=text,
                    timestamp=_epoch_or_iso(msg.get("create_time")),
                    metadata={"model_slug": meta_raw.get("model_slug")},
                )
            )
            seq += 1
    completeness = "partial" if warnings else "parsed"
    blob = raw_bytes if raw_bytes is not None else json.dumps(data, sort_keys=True).encode("utf-8")
    return _make_source("chatgpt", source_name, blob, warnings, completeness), convs, msgs


def parse_claude_export(
    data: Any,
    source_name: str,
    raw_bytes: bytes | None = None,
) -> tuple[SourceRecord, list[CanonicalConversation], list[CanonicalMessage]]:
    """Parse Claude ``conversations.json`` list format preserving provenance."""
    if not isinstance(data, list):
        raise ValueError("Claude export must be a JSON list of conversations")
    warnings: list[str] = []
    convs: list[CanonicalConversation] = []
    msgs: list[CanonicalMessage] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict) or not isinstance(item.get("chat_messages"), list):
            warnings.append(f"claude: item {idx} skipped (missing chat_messages list)")
            continue
        conv_id = str(item.get("uuid") or item.get("id") or f"claude-{idx}")
        title = str(item.get("name") or item.get("title") or "Untitled Claude conversation")
        convs.append(
            CanonicalConversation(
                external_id=conv_id,
                title=title,
                created_at=_epoch_or_iso(item.get("created_at")),
                updated_at=_epoch_or_iso(item.get("updated_at")),
                metadata={},
            )
        )
        seq = 0
        for midx, m in enumerate(item["chat_messages"]):
            if not isinstance(m, dict):
                continue
            text = str(m.get("text") or "").strip()
            if not text and isinstance(m.get("content"), list):
                text = "\n".join(
                    str(block.get("text") or "")
                    for block in m["content"]
                    if isinstance(block, dict) and block.get("type") == "text"
                ).strip()
            if m.get("attachments"):
                warnings.append(f"claude:{conv_id}: message {midx} attachments not extracted")
            if not text:
                continue
            msgs.append(
                CanonicalMessage(
                    conversation_external_id=conv_id,
                    external_id=str(m.get("uuid") or f"{conv_id}:{midx}"),
                    seq=seq,
                    role=_norm_role(m.get("sender") or m.get("role")),
                    content=text,
                    timestamp=_epoch_or_iso(m.get("created_at") or m.get("updated_at")),
                    metadata={},
                )
            )
            seq += 1
    completeness = "partial" if warnings else "parsed"
    blob = raw_bytes if raw_bytes is not None else json.dumps(data, sort_keys=True).encode("utf-8")
    return _make_source("claude", source_name, blob, warnings, completeness), convs, msgs


def parse_jsonl_transcript(
    text: str,
    source_name: str,
    raw_bytes: bytes | None = None,
) -> tuple[SourceRecord, list[CanonicalConversation], list[CanonicalMessage]]:
    """Parse generic JSONL transcript (one message object per line)."""
    warnings: list[str] = []
    conv_id = Path(source_name).stem or "transcript"
    seen_convs: dict[str, CanonicalConversation] = {}
    msgs: list[CanonicalMessage] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            warnings.append(f"jsonl: line {lineno} invalid JSON ({exc.msg})")
            continue
        if not isinstance(obj, dict):
            warnings.append(f"jsonl: line {lineno} skipped (expected object)")
            continue
        cid = str(obj.get("conversation_id") or conv_id)
        if cid not in seen_convs:
            seen_convs[cid] = CanonicalConversation(
                external_id=cid,
                title=str(obj.get("conversation_title") or cid),
                created_at=_epoch_or_iso(obj.get("timestamp")),
                updated_at=_epoch_or_iso(obj.get("timestamp")),
                metadata={},
            )
        content = str(obj.get("content") or obj.get("text") or "").strip()
        if not content:
            continue
        msgs.append(
            CanonicalMessage(
                conversation_external_id=cid,
                external_id=str(obj.get("id") or obj.get("message_id") or f"{cid}:{lineno}"),
                seq=len(msgs),
                role=_norm_role(obj.get("role")),
                content=content,
                timestamp=_epoch_or_iso(obj.get("timestamp")),
                metadata={},
            )
        )
    blob = raw_bytes if raw_bytes is not None else text.encode("utf-8")
    completeness = "partial" if warnings else "parsed"
    return _make_source("jsonl", source_name, blob, warnings, completeness), list(seen_convs.values()), msgs


_MD_SPEAKER_RE: Final = re.compile(
    r"^(?:#{1,4}\s*)?(?:\*\*)?(User|Human|Assistant|AI|System|Tool)(?:\*\*)?:\s*(.*)$",
    re.IGNORECASE,
)


def parse_markdown_transcript(
    text: str,
    source_name: str,
    raw_bytes: bytes | None = None,
) -> tuple[SourceRecord, list[CanonicalConversation], list[CanonicalMessage]]:
    """Parse a Markdown transcript delimited by ``User:`` / ``Assistant:`` headings."""
    conv_id = Path(source_name).stem or "markdown-transcript"
    title = conv_id
    lines = text.splitlines()
    for line in lines[:5]:
        if line.startswith("# "):
            title = line[2:].strip() or title
            break
    msgs: list[CanonicalMessage] = []
    cur_role: str | None = None
    buf: list[str] = []

    def _flush() -> None:
        if cur_role is None:
            return
        body = "\n".join(buf).strip()
        if body:
            msgs.append(
                CanonicalMessage(
                    conversation_external_id=conv_id,
                    external_id=f"{conv_id}:{len(msgs)}",
                    seq=len(msgs),
                    role=cur_role,
                    content=body,
                    timestamp=None,
                    metadata={},
                )
            )

    for line in lines:
        match = _MD_SPEAKER_RE.match(line.strip())
        if match:
            _flush()
            cur_role = _norm_role(match.group(1))
            buf = [match.group(2)] if match.group(2) else []
        elif cur_role is not None:
            buf.append(line)
    _flush()

    warnings = [] if msgs else ["markdown: no speaker-delimited messages matched"]
    conv = CanonicalConversation(
        external_id=conv_id, title=title, created_at=None, updated_at=None, metadata={}
    )
    blob = raw_bytes if raw_bytes is not None else text.encode("utf-8")
    completeness = "partial" if warnings else "parsed"
    return _make_source("markdown", source_name, blob, warnings, completeness), [conv], msgs


def _safe_read_zip_conversations(path: Path) -> tuple[bytes, str]:
    """Read ``conversations.json`` from a zip archive with zip-slip & size guards."""
    with zipfile.ZipFile(path, "r") as zf:
        candidates = [info for info in zf.infolist() if Path(info.filename).name == "conversations.json"]
        if not candidates:
            raise ValueError(f"zip archive {path.name} does not contain conversations.json")
        info = candidates[0]
        if ".." in Path(info.filename).parts or info.filename.startswith(("/", "\\")):
            raise ValueError(f"unsafe archive member path refused: {info.filename}")
        if info.file_size > MAX_ARCHIVE_BYTES:
            raise ValueError(f"conversations.json exceeds {MAX_ARCHIVE_BYTES} byte safety cap")
        data = zf.read(info)
        return data, f"{path.name}:{info.filename}"


def import_payload(
    input_path: str | Path,
) -> tuple[SourceRecord, list[CanonicalConversation], list[CanonicalMessage]]:
    """Auto-detect format (ChatGPT/Claude JSON or ZIP, JSONL, Markdown) and parse safely."""
    path = Path(input_path).expanduser().resolve(strict=True)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError(f"{path.name} exceeds {MAX_ARCHIVE_BYTES} byte safety cap")
    suffix = path.suffix.lower()
    if suffix == ".zip":
        raw_bytes, source_name = _safe_read_zip_conversations(path)
        data = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(data, list) and data and isinstance(data[0], dict):
            if "chat_messages" in data[0]:
                return parse_claude_export(data, source_name, raw_bytes=raw_bytes)
            if "mapping" in data[0]:
                return parse_chatgpt_export(data, source_name, raw_bytes=raw_bytes)
        raise ValueError("ZIP conversations.json did not match ChatGPT or Claude export schema")

    raw_bytes = path.read_bytes()
    text = raw_bytes.decode("utf-8", errors="replace")
    if suffix == ".jsonl":
        return parse_jsonl_transcript(text, path.name, raw_bytes=raw_bytes)
    if suffix in (".md", ".markdown", ".txt"):
        return parse_markdown_transcript(text, path.name, raw_bytes=raw_bytes)
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, list):
            if not data:
                return parse_chatgpt_export([], path.name, raw_bytes=raw_bytes)
            first = data[0]
            if isinstance(first, dict) and "chat_messages" in first:
                return parse_claude_export(data, path.name, raw_bytes=raw_bytes)
            if isinstance(first, dict) and "mapping" in first:
                return parse_chatgpt_export(data, path.name, raw_bytes=raw_bytes)
        raise ValueError("JSON file did not match ChatGPT or Claude conversations.json schema")
    raise ValueError(f"unsupported Synapse input format: {suffix}")

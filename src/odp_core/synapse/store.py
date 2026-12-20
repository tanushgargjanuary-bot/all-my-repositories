"""SQLite + FTS5 local-first store for Synapse sources, conversations, and messages."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .adapters import CanonicalConversation, CanonicalMessage, SourceRecord

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _safe_fts_query(query: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(query or "")
    return " OR ".join(f'"{t}"' for t in tokens[:16])


class SynapseStore:
    """Durable, idempotent local SQLite store with optional FTS5 full-text search."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._has_fts5 = False
        with self._connect() as conn:
            self._init_schema(conn)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS synapse_sources (
                source_id TEXT PRIMARY KEY,
                adapter TEXT NOT NULL,
                adapter_version TEXT NOT NULL,
                source_name TEXT NOT NULL,
                source_sha256 TEXT NOT NULL UNIQUE,
                byte_size INTEGER NOT NULL,
                imported_at TEXT NOT NULL,
                completeness TEXT NOT NULL,
                warnings_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS synapse_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL REFERENCES synapse_sources(source_id) ON DELETE CASCADE,
                source_sha256 TEXT NOT NULL,
                external_id TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT,
                updated_at TEXT,
                metadata_json TEXT NOT NULL,
                UNIQUE(source_sha256, external_id)
            );

            CREATE TABLE IF NOT EXISTS synapse_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL REFERENCES synapse_sources(source_id) ON DELETE CASCADE,
                source_sha256 TEXT NOT NULL,
                conversation_external_id TEXT NOT NULL,
                external_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT,
                metadata_json TEXT NOT NULL,
                UNIQUE(source_sha256, conversation_external_id, external_id)
            );
            """
        )
        try:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS synapse_messages_fts
                USING fts5(content, conversation_external_id, role, content='synapse_messages', content_rowid='id')
                """
            )
            self._has_fts5 = True
        except sqlite3.OperationalError:
            self._has_fts5 = False

    def ingest(
        self,
        source: SourceRecord,
        conversations: list[CanonicalConversation],
        messages: list[CanonicalMessage],
    ) -> dict[str, Any]:
        """Idempotently ingest a parsed source archive without duplicating records."""
        inserted_convs = 0
        inserted_msgs = 0
        skipped_msgs = 0
        duplicate_source = False

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT source_id FROM synapse_sources WHERE source_sha256 = ?",
                (source.source_sha256,),
            ).fetchone()
            if existing is not None:
                duplicate_source = True
                source_id = str(existing["source_id"])
            else:
                source_id = source.source_id
                conn.execute(
                    """
                    INSERT INTO synapse_sources(
                        source_id, adapter, adapter_version, source_name, source_sha256,
                        byte_size, imported_at, completeness, warnings_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source.source_id,
                        source.adapter,
                        source.adapter_version,
                        source.source_name,
                        source.source_sha256,
                        source.byte_size,
                        source.imported_at,
                        source.completeness,
                        json.dumps(list(source.warnings)),
                    ),
                )

            for conv in conversations:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO synapse_conversations(
                        source_id, source_sha256, external_id, title,
                        created_at, updated_at, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        source.source_sha256,
                        conv.external_id,
                        conv.title,
                        conv.created_at,
                        conv.updated_at,
                        json.dumps(conv.metadata, sort_keys=True),
                    ),
                )
                inserted_convs += cur.rowcount

            for msg in messages:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO synapse_messages(
                        source_id, source_sha256, conversation_external_id,
                        external_id, seq, role, content, timestamp, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        source.source_sha256,
                        msg.conversation_external_id,
                        msg.external_id,
                        msg.seq,
                        msg.role,
                        msg.content,
                        msg.timestamp,
                        json.dumps(msg.metadata, sort_keys=True),
                    ),
                )
                if cur.rowcount == 1:
                    inserted_msgs += 1
                    if self._has_fts5:
                        conn.execute(
                            "INSERT INTO synapse_messages_fts(rowid, content, conversation_external_id, role) VALUES (?, ?, ?, ?)",
                            (cur.lastrowid, msg.content, msg.conversation_external_id, msg.role),
                        )
                else:
                    skipped_msgs += 1

        return {
            "source_id": source_id,
            "source_sha256": source.source_sha256,
            "adapter": source.adapter,
            "duplicate_source": duplicate_source,
            "inserted_conversations": inserted_convs,
            "inserted_messages": inserted_msgs,
            "skipped_duplicate_messages": skipped_msgs,
            "completeness": source.completeness,
            "warnings": list(source.warnings),
            "fts5_enabled": self._has_fts5,
        }

    def search(
        self,
        query: str,
        *,
        adapter: str | None = None,
        role: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Search preserved messages with FTS5 ranking (or deterministic LIKE fallback)."""
        limit = max(1, min(200, int(limit)))
        where_extra = []
        params_extra: list[Any] = []
        if adapter:
            where_extra.append("s.adapter = ?")
            params_extra.append(adapter)
        if role:
            where_extra.append("m.role = ?")
            params_extra.append(role)
        extra_sql = (" AND " + " AND ".join(where_extra)) if where_extra else ""

        fts_q = _safe_fts_query(query)
        with self._connect() as conn:
            if self._has_fts5 and fts_q:
                rows = conn.execute(
                    f"""
                    SELECT m.source_id, m.source_sha256, s.adapter,
                           m.conversation_external_id AS conversation_id,
                           COALESCE(c.title, m.conversation_external_id) AS conversation_title,
                           m.external_id AS message_id, m.role, m.timestamp, m.content,
                           -bm25(synapse_messages_fts) AS score
                    FROM synapse_messages_fts
                    JOIN synapse_messages m ON m.id = synapse_messages_fts.rowid
                    JOIN synapse_sources s ON s.source_id = m.source_id
                    LEFT JOIN synapse_conversations c
                      ON c.source_sha256 = m.source_sha256
                     AND c.external_id = m.conversation_external_id
                    WHERE synapse_messages_fts MATCH ?{extra_sql}
                    ORDER BY bm25(synapse_messages_fts) ASC, m.id ASC
                    LIMIT ?
                    """,
                    (fts_q, *params_extra, limit),
                ).fetchall()
            else:
                pattern = f"%{query.strip()}%"
                rows = conn.execute(
                    f"""
                    SELECT m.source_id, m.source_sha256, s.adapter,
                           m.conversation_external_id AS conversation_id,
                           COALESCE(c.title, m.conversation_external_id) AS conversation_title,
                           m.external_id AS message_id, m.role, m.timestamp, m.content,
                           1.0 AS score
                    FROM synapse_messages m
                    JOIN synapse_sources s ON s.source_id = m.source_id
                    LEFT JOIN synapse_conversations c
                      ON c.source_sha256 = m.source_sha256
                     AND c.external_id = m.conversation_external_id
                    WHERE m.content LIKE ?{extra_sql}
                    ORDER BY m.id DESC
                    LIMIT ?
                    """,
                    (pattern, *params_extra, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            sources = conn.execute("SELECT COUNT(*) FROM synapse_sources").fetchone()[0]
            convs = conn.execute("SELECT COUNT(*) FROM synapse_conversations").fetchone()[0]
            msgs = conn.execute("SELECT COUNT(*) FROM synapse_messages").fetchone()[0]
            by_adapter = {
                row["adapter"]: int(row["cnt"])
                for row in conn.execute(
                    "SELECT adapter, COUNT(*) AS cnt FROM synapse_sources GROUP BY adapter ORDER BY adapter"
                ).fetchall()
            }
        return {
            "sources": int(sources),
            "conversations": int(convs),
            "messages": int(msgs),
            "by_adapter": by_adapter,
            "fts5_enabled": self._has_fts5,
        }

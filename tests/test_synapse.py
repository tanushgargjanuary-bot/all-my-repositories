"""Unit and contract tests for odp_core.synapse (adapters, SQLite/FTS5, redaction, packets, CLI)."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

from odp_core import cli
from odp_core.synapse import (
    SCHEMA_VERSION,
    SynapseStore,
    build_context_packet,
    import_payload,
    parse_chatgpt_export,
    parse_claude_export,
    parse_jsonl_transcript,
    parse_markdown_transcript,
    render_packet_markdown,
)

ROOT = Path(__file__).resolve().parents[1]
PACKET_SCHEMA = json.loads(
    (ROOT / "schemas" / "synapse-context-packet.schema.json").read_text(encoding="utf-8")
)


def _chatgpt_fixture() -> list[dict]:
    return [
        {
            "id": "conv-gpt-1",
            "title": "Architecture Design",
            "create_time": 1730000000.0,
            "current_node": "n3",
            "mapping": {
                "n1": {
                    "id": "n1",
                    "parent": None,
                    "message": {
                        "id": "m1",
                        "author": {"role": "user"},
                        "create_time": 1730000001.0,
                        "content": {"parts": ["How should we design Synapse provenance?"]},
                    },
                },
                "n2": {
                    "id": "n2",
                    "parent": "n1",
                    "message": {
                        "id": "m2",
                        "author": {"role": "assistant"},
                        "create_time": 1730000002.0,
                        "content": {
                            "parts": [
                                "Store SHA-256 digests and redact secrets like ghp_" + "A" * 36,
                                {"content_type": "image_asset_pointer"},
                            ]
                        },
                        "metadata": {"model_slug": "gpt-4o"},
                    },
                },
                "n3": {
                    "id": "n3",
                    "parent": "n2",
                    "message": {
                        "id": "m3",
                        "author": {"role": "user"},
                        "create_time": 1730000003.0,
                        "content": {"parts": ["Keep provenance immutable and export context packets."]},
                    },
                },
            },
        }
    ]


def _claude_fixture() -> list[dict]:
    return [
        {
            "uuid": "conv-claude-1",
            "name": "Devkit Strategy",
            "created_at": "2026-11-10T10:00:00Z",
            "chat_messages": [
                {
                    "uuid": "cm1",
                    "sender": "human",
                    "text": "Consolidate the 16 Devkit workflows into one CI matrix.",
                    "created_at": "2026-11-10T10:00:01Z",
                },
                {
                    "uuid": "cm2",
                    "sender": "assistant",
                    "text": "Merge redundant test wrappers into ci.yml with pinned actions.",
                    "created_at": "2026-11-10T10:00:05Z",
                    "attachments": [{"file_name": "diagram.png"}],
                },
            ],
        }
    ]


class SynapseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db_path = self.dir / "synapse.sqlite3"

    def test_chatgpt_tree_and_idempotent_ingest(self) -> None:
        source, convs, msgs = parse_chatgpt_export(_chatgpt_fixture(), "chatgpt.json")
        self.assertEqual(source.adapter, "chatgpt")
        self.assertEqual(source.completeness, "partial")  # non-text image pointer warning
        self.assertEqual(len(convs), 1)
        self.assertEqual([m.seq for m in msgs], [0, 1, 2])
        self.assertEqual([m.role for m in msgs], ["user", "assistant", "user"])

        store = SynapseStore(self.db_path)
        first = store.ingest(source, convs, msgs)
        self.assertFalse(first["duplicate_source"])
        self.assertEqual(first["inserted_messages"], 3)

        second = store.ingest(source, convs, msgs)
        self.assertTrue(second["duplicate_source"])
        self.assertEqual(second["inserted_messages"], 0)
        self.assertEqual(second["skipped_duplicate_messages"], 3)
        self.assertEqual(store.stats()["messages"], 3)

    def test_claude_export_and_attachment_warning(self) -> None:
        source, convs, msgs = parse_claude_export(_claude_fixture(), "claude.json")
        self.assertEqual(source.adapter, "claude")
        self.assertEqual(len(convs), 1)
        self.assertEqual(msgs[0].role, "user")
        self.assertTrue(any("attachments not extracted" in w for w in source.warnings))

    def test_jsonl_and_markdown_transcripts(self) -> None:
        jsonl = "\n".join(
            [
                json.dumps({"role": "user", "content": "Check provenance hash"}),
                "not-json",
                json.dumps({"role": "assistant", "content": "Provenance hash verified"}),
            ]
        )
        src_j, _, msgs_j = parse_jsonl_transcript(jsonl, "demo.jsonl")
        self.assertEqual(len(msgs_j), 2)
        self.assertEqual(src_j.completeness, "partial")

        md = "# Design Sync\n\nUser: Plan Synapse v0.1\n\nAssistant: Use SQLite FTS5.\n"
        src_m, convs_m, msgs_m = parse_markdown_transcript(md, "sync.md")
        self.assertEqual(src_m.completeness, "parsed")
        self.assertEqual(convs_m[0].title, "Design Sync")
        self.assertEqual(len(msgs_m), 2)

    def test_zip_import_and_zip_slip_guard(self) -> None:
        good_zip = self.dir / "export.zip"
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("conversations.json", json.dumps(_chatgpt_fixture()))
        src, _, msgs = import_payload(good_zip)
        self.assertEqual(src.adapter, "chatgpt")
        self.assertEqual(len(msgs), 3)

        bad_zip = self.dir / "evil.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("../conversations.json", json.dumps(_chatgpt_fixture()))
        with self.assertRaisesRegex(ValueError, "unsafe archive member"):
            import_payload(bad_zip)

    def test_context_packet_schema_redaction_and_budget(self) -> None:
        store = SynapseStore(self.db_path)
        store.ingest(*parse_chatgpt_export(_chatgpt_fixture(), "chatgpt.json"))
        store.ingest(*parse_claude_export(_claude_fixture(), "claude.json"))

        packet = build_context_packet(store, "provenance redact", token_budget=400, limit=10)
        Draft202012Validator(PACKET_SCHEMA).validate(packet)
        self.assertEqual(packet["schema_version"], SCHEMA_VERSION)
        self.assertEqual(packet["trust"], "untrusted_evidence")
        self.assertTrue(packet["redacted"])
        self.assertIn("github-token", packet["redaction_labels"])
        rendered_json = json.dumps(packet)
        self.assertNotIn("ghp_" + "A" * 36, rendered_json)
        self.assertIn("[REDACTED]", rendered_json)

        md = render_packet_markdown(packet)
        self.assertIn("untrusted_evidence", md)
        self.assertIn("provenance:", md)

        # Tiny budget truncates cleanly without crashing
        tiny = build_context_packet(store, "provenance", token_budget=20, limit=10)
        Draft202012Validator(PACKET_SCHEMA).validate(tiny)
        self.assertTrue(tiny["truncated"])
        self.assertLessEqual(tiny["estimated_tokens"], 20)

    def test_cli_end_to_end(self) -> None:
        src_file = self.dir / "claude_export.json"
        src_file.write_text(json.dumps(_claude_fixture()), encoding="utf-8")
        out_packet = self.dir / "packet.json"

        with patch("sys.stdout", new_callable=StringIO) as buf:
            rc = cli.main(["synapse-import", "--db", str(self.db_path), "--input", str(src_file)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["inserted_messages"], 2)

        with patch("sys.stdout", new_callable=StringIO) as buf:
            rc = cli.main(["synapse-stats", "--db", str(self.db_path)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["messages"], 2)

        rc = cli.main([
            "synapse-export",
            "--db", str(self.db_path),
            "--query", "workflows",
            "--output", str(out_packet),
        ])
        self.assertEqual(rc, 0)
        packet = json.loads(out_packet.read_text(encoding="utf-8"))
        Draft202012Validator(PACKET_SCHEMA).validate(packet)
        self.assertEqual(len(packet["items"]), 1)

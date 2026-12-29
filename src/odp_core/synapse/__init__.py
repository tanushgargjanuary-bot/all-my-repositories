"""Synapse — local-first provenance, ingestion, search, and context-packet engine.

Implements the realistic v0.1 core of the Synapse specification directly inside
the Hub instead of creating a fourth disconnected repository silo.
"""

from .adapters import (
    ADAPTER_VERSION,
    CanonicalConversation,
    CanonicalMessage,
    SourceRecord,
    import_payload,
    parse_chatgpt_export,
    parse_claude_export,
    parse_jsonl_transcript,
    parse_markdown_transcript,
)
from .packet import SCHEMA_VERSION, build_context_packet, estimate_tokens, render_packet_markdown
from .store import SynapseStore

__all__ = [
    "ADAPTER_VERSION",
    "SCHEMA_VERSION",
    "CanonicalConversation",
    "CanonicalMessage",
    "SourceRecord",
    "SynapseStore",
    "build_context_packet",
    "estimate_tokens",
    "import_payload",
    "parse_chatgpt_export",
    "parse_claude_export",
    "parse_jsonl_transcript",
    "parse_markdown_transcript",
    "render_packet_markdown",
]

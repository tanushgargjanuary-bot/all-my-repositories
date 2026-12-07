"""Structured, secret-safe diagnostics for the ODP control plane.

Agentic systems fail in ways that are hard to reconstruct after the fact: a
policy denial, a stale revision, a reconciliation-required action or a provider
timeout. Operators need a durable, machine-readable trail of *what* happened and
*why*, while agents must never receive secrets or unnecessary personal data.

This module keeps the observability layer deliberately small:

* One configured interpreter-wide logger (``odp``) with a deterministic,
  JSON-per-line formatter so logs can be diffed, grepped and shipped.
* ``log_event`` attaches ``event``/``outcome``/``reason_code`` fields rather than
  free-form prose, so dashboards and alerts can key on stable names.
* Every free-text field passes through :func:`odp_core.redaction.redact` before
  it is emitted, so a token leaked into an exception message does not become a
  second copy of that secret in the log store.

It is intentionally *not* a metrics exporter, a tracing backend or a tamper-proof
audit ledger. The hash-chained audit stores remain authoritative for security
events; logs are for diagnosis. See ``docs/SECURITY.md`` and ADR 0008.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Final

from .redaction import redact

_LOGGER_NAME: Final = "odp"
_LEVELS: Final = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
# Free-text values are truncated after redaction so one pathological message
# cannot bloat the log store or mask later lines.
_MAX_VALUE_LENGTH: Final = 2048

# Attributes present on every LogRecord; anything else was supplied by the caller
# via ``extra=`` and is safe to serialise into the structured fields.
_RESERVED: Final = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()
) | {"message", "asctime", "event", "outcome", "reason_code"}


def _sanitise(value: Any) -> Any:
    """Return a JSON-safe, redacted, bounded representation of ``value``."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        cleaned, labels = redact(value)
        if labels:
            cleaned = f"{cleaned} [redacted:{','.join(labels)}]"
        return cleaned[:_MAX_VALUE_LENGTH]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_sanitise(item) for item in value]
    if isinstance(value, dict):
        # Keys can also carry secrets (e.g. a URL with embedded credentials).
        return {str(_sanitise(key)): _sanitise(item) for key, item in value.items()}
    return _sanitise(str(value))


class JsonFormatter(logging.Formatter):
    """Render a log record as one JSON object per line.

    Deterministic key order and UTC timestamps make the output diff-friendly and
    safe to ingest into any log store that understands line-delimited JSON.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.funcName or "log"),
            "message": _sanitise(record.getMessage()),
        }
        outcome = getattr(record, "outcome", None)
        if outcome is not None:
            payload["outcome"] = _sanitise(outcome)
        reason = getattr(record, "reason_code", None)
        if reason is not None:
            payload["reason_code"] = _sanitise(reason)
        fields = {
            key: _sanitise(value)
            for key, value in vars(record).items()
            if key not in _RESERVED and not key.startswith("_")
        }
        if fields:
            payload["fields"] = fields
        if record.exc_info:
            # Flatten the traceback to a redacted string; never emit the raw tuple.
            payload["exception"] = _sanitise(self.formatException(record.exc_info))
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def configure_logging(level: str = "INFO", *, stream=None, force: bool = False) -> logging.Logger:
    """Configure the shared ``odp`` logger exactly once and return it.

    ``level`` is validated case-insensitively. Calling this again with
    ``force=False`` (the default) is a no-op when the logger is already
    configured, so import-time configuration and explicit CLI configuration do
    not fight each other.
    """
    normalised = str(level).strip().upper()
    if normalised not in _LEVELS:
        raise ValueError(f"invalid log level: {level!r}")
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers and not force:
        # Level changes must still take effect even when handlers already exist
        # (for example ODP_LOG_LEVEL applied after an import-time default).
        logger.setLevel(normalised)
        return logger
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(normalised)
    # Keep the control plane's records out of unrelated root handlers.
    logger.propagate = False
    return logger


def get_logger() -> logging.Logger:
    """Return the configured ``odp`` logger, configuring defaults on first use."""
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        configure_logging("INFO")
    return logger


def log_event(event: str, *, level: str = "INFO", outcome: str | None = None,
              reason_code: str | None = None, **fields: Any) -> None:
    """Emit one structured diagnostic event.

    ``event`` should be a stable dotted name such as ``"lease.acquire"`` or
    ``"policy.deny"``. Ad-hoc prose belongs in ``message=`` so downstream tools
    can group on ``event`` without parsing text.
    """
    logger = get_logger()
    numeric = getattr(logging, str(level).upper(), None)
    if not isinstance(numeric, int):
        raise ValueError(f"invalid log level: {level!r}")
    if not isinstance(event, str) or not event.strip():
        raise ValueError("event name is required")
    # Pillow these through to logging rather than stuffing them into ``extra``,
    # which would collide with reserved LogRecord attributes.
    log_kwargs = {key: fields.pop(key) for key in ("exc_info", "stack_info", "stacklevel")
                  if key in fields}
    logger.log(
        numeric,
        str(fields.pop("message", event)),
        extra={"event": event, "outcome": outcome, "reason_code": reason_code, **fields},
        **log_kwargs,
    )

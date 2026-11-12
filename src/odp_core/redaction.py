"""Redaction of secret-shaped content before it is persisted or emitted.

Repository files are untrusted input. A target repository can contain a committed
credential, a private key or a connection string, and this hub reads those files.
The hub must not become a second copy of another project's secrets: discovery
classifies the content, and the original bytes stay in the source repository,
where the provider's own secret scanning can address them.

The patterns here are a defence-in-depth filter, not a secret scanner. They are
deliberately conservative: a match replaces the whole value so a partial secret
cannot leak through a prefix or suffix. Anything not matched passes through
unchanged, so this function cannot be relied on as a guarantee that content is
secret-free. That limitation is stated in the documentation rather than hidden.
"""

from __future__ import annotations

import re
from typing import Final

REDACTED: Final = "[REDACTED]"

# Ordered so the most specific pattern wins. Each entry is (label, compiled regex).
# Values are captured so only the secret itself is removed, keeping surrounding
# context (the key name) visible for evidence purposes.
_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "private-key-block",
        re.compile(
            r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"
            r".*?-----END (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b")),
    (
        "github-token",
        re.compile(
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,255}\b|\bgithub_pat_[A-Za-z0-9_]{22,255}\b"
        ),
    ),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe-key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("url-credentials", re.compile(r"(?P<scheme>\w+://)[^/\s:@]+:[^/\s@]+@")),
    ("bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}=*")),
    # Matches both quoted and bare values. YAML and .env files rarely quote secrets,
    # so a quoted-only pattern misses the common case.
    # No leading \b: it does not fire between "_" and the key name, which would miss
    # DATABASE_PASSWORD and AWS_SECRET_ACCESS_KEY, the most common real cases.
    (
        "generic-assignment",
        re.compile(
            r"(?i)(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|"
            r"secret[_-]?key|client[_-]?secret|private[_-]?key|auth[_-]?token)"
            r"\s*[:=]\s*(?P<quote>['\"]?)(?P<value>[^'\"\s,;]{8,})(?P=quote)"
        ),
    ),
)

# A URL with embedded credentials keeps its scheme so the evidence stays readable.
_URL_CREDENTIALS = _PATTERNS[-3][1]


def redact(text: str) -> tuple[str, tuple[str, ...]]:
    """Return ``(redacted_text, labels)``.

    ``labels`` names each pattern that fired, in first-match order, so callers can
    record *that* a file contains a secret-shaped value without recording the value.
    """
    if not isinstance(text, str):
        raise TypeError("redact() expects str")
    labels: list[str] = []
    result = text
    for label, pattern in _PATTERNS:
        if label == "url-credentials":

            def _keep_scheme(match: re.Match[str]) -> str:
                return match.group("scheme") + REDACTED + "@"

            result, hits = pattern.subn(_keep_scheme, result)
        elif label == "generic-assignment":

            def _keep_key(match: re.Match[str], _text: str = "") -> str:
                quote = match.group("quote")
                start = match.span("value")[0]
                prefix = match.string[match.start() : start]
                return prefix + REDACTED + quote

            result, hits = pattern.subn(_keep_key, result)
        else:
            result, hits = pattern.subn(REDACTED, result)
        if hits:
            labels.append(label)
    return result, tuple(labels)


def contains_secret(text: str) -> bool:
    """True when any redaction pattern matches. Used by tests and preflight checks."""
    _, labels = redact(text)
    return bool(labels)

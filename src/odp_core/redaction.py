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

_PRIVATE_KEY_LABEL: Final = (
    r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"
)

# Ordered so the most specific pattern wins. Each entry is (label, compiled regex).
# Values are captured so only the secret itself is removed, keeping surrounding
# context (the key name) visible for evidence purposes.
_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "private-key-block",
        re.compile(
            _PRIVATE_KEY_LABEL + r".*?-----END (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?"
            r"PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
    # A truncated key file, or one whose tail falls outside the read budget, has no END
    # marker. Treat a bare BEGIN header as "everything after this is secret" so a
    # partial key cannot be stored just because the file was cut short.
    ("private-key-unterminated", re.compile(_PRIVATE_KEY_LABEL + r".*", re.DOTALL)),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b")),
    (
        "github-token",
        re.compile(
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,255}\b|\bgithub_pat_[A-Za-z0-9_]{22,255}\b"
        ),
    ),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("groq-key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("xai-key", re.compile(r"\bxai-[A-Za-z0-9]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe-key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("azure-storage-key", re.compile(r"\bAccountKey\s*=\s*[A-Za-z0-9+/=]{40,}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36,}\b")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{34,}\b")),
    ("twilio-key", re.compile(r"\bSK[0-9a-fA-F]{32}\b")),
    ("sendgrid-key", re.compile(r"\bSG\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\b")),
    (
        "discord-bot-token",
        re.compile(r"\b[MNO][A-Za-z0-9_-]{23,}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}\b"),
    ),
    ("url-credentials", re.compile(r"(?P<scheme>\w+://)[^/\s:@]+:[^/\s@]+@")),
    ("bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}=*")),
    # Matches both quoted and bare values. YAML and .env files rarely quote secrets,
    # so a quoted-only pattern misses the common case. A quoted value may contain
    # spaces (`password: "two words"`), so the quoted branches allow them; the bare
    # branch keeps the original "no whitespace" rule.
    # No leading \b: it does not fire between "_" and the key name, which would miss
    # DATABASE_PASSWORD and AWS_SECRET_ACCESS_KEY, the most common real cases.
    (
        "generic-assignment",
        re.compile(
            r"(?i)(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|"
            r"secret[_-]?key|client[_-]?secret|private[_-]?key|auth[_-]?token)"
            r"\s*[:=]\s*"
            r"(?:'(?P<sq>[^'\n]{4,})'|\"(?P<dq>[^\"\n]{4,})\"|(?P<bare>[^'\"\s,;]{8,}))"
        ),
    ),
)


# Labels that identify a credential with high confidence (a known token format,
# a private-key block, a URL-embedded password). ``generic-assignment`` is
# deliberately excluded: it matches ordinary source and documentation such as
# ``token = os.environ.get(...)`` and is useful for runtime redaction but too
# noisy to fail a commit gate. ``tools/check_secrets.py`` uses this set.
HIGH_CONFIDENCE_LABELS: Final[frozenset[str]] = frozenset(
    label for label, _ in _PATTERNS if label != "generic-assignment"
)


def _keep_scheme(match: re.Match[str]) -> str:
    return match.group("scheme") + REDACTED + "@"


def _keep_key(match: re.Match[str]) -> str:
    """Replace only the value, preserving the key name and any quotation marks."""
    for group, closing in (("sq", "'"), ("dq", '"'), ("bare", "")):
        value = match.group(group)
        if value is not None:
            prefix = match.string[match.start() : match.start(group)]
            return prefix + REDACTED + closing
    return REDACTED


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
            result, hits = pattern.subn(_keep_scheme, result)
        elif label == "generic-assignment":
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

"""Platform-wide exception hierarchy for expected, fail-closed ODP errors.

Two rules keep this module small and useful:

1. Every *expected* operational failure eventually derives from :class:`ODPError`
   so a single boundary can turn it into a stable exit code and a redacted
   message instead of a traceback. Unexpected ``KeyError``/``TypeError`` values
   keep propagating loudly: they are programming defects, not user outcomes.
2. Importing this module must not import any other ODP module. It is the base of
   the dependency graph; providers, stores and the CLI all import it.
"""
from __future__ import annotations


class ODPError(Exception):
    """Base error for expected platform failures."""


class ConfigurationError(ODPError):
    """Raised when configuration is invalid."""


class PolicyDenied(ODPError):
    """Raised when an action fails policy evaluation."""


class ProviderError(ODPError):
    """Raised when a provider (GitHub, local filesystem, ...) cannot be used.

    Provider reads are read-only and may legitimately fail: a token can be
    absent, an API can rate-limit, a path can be unreadable. Callers should be
    able to catch these without knowing the provider-specific class.
    """


class StorageError(ODPError):
    """Raised when a local SQLite store cannot be read, migrated or written."""


class OperationsFailure(ODPError):
    """Raised when a local operational action (backup, restore) cannot complete."""


class WorkflowFailure(ODPError):
    """Raised when a portfolio workflow (scan, grant, task, proposal) is invalid."""

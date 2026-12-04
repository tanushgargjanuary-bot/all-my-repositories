"""Platform-wide exception hierarchy for expected, fail-closed ODP errors."""

class ODPError(Exception):
    """Base error for expected platform failures."""


class ConfigurationError(ODPError):
    """Raised when configuration is invalid."""


class PolicyDenied(ODPError):
    """Raised when an action fails policy evaluation."""

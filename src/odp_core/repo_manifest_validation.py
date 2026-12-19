"""Canonical validator for organization repository manifests.

Consumers must use this entrypoint so the custom ip-or-cidr format is
checked semantically, not merely treated as an unknown JSON Schema format.
"""
from ipaddress import ip_interface
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


_FORMAT_CHECKER = FormatChecker()


@_FORMAT_CHECKER.checks("ip-or-cidr")
def _is_ip_or_cidr(value):
    """Return whether value is an IPv4/IPv6 address or valid interface/CIDR."""
    if not isinstance(value, str):
        return True  # The schema's type constraint reports non-strings.
    try:
        ip_interface(value)
        return True
    except ValueError:
        return False


def repository_manifest_validator(schema_path):
    """Load and validate the repository schema with all project formats enabled.

    The returned validator is the canonical validation API for repository
    manifests. Calling validate(instance) raises ValidationError on any
    schema or semantic-format violation.
    """
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=_FORMAT_CHECKER)

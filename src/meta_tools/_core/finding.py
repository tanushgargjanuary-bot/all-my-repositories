"""finding.py -- Finding model with fingerprint and confidence scoring."""

from __future__ import annotations


from .report import Finding


# Re-export Finding from report for backward-compatible imports
__all__ = ["Finding"]

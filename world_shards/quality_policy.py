"""Shared, provider-independent editorial quality policy.

This module intentionally contains only deterministic policy decisions and the
quality rejection exception. Provider calls, persistence, and section-specific
reviewers remain in their existing modules during the behavior-preserving
extraction phase.
"""


class QualityGateError(RuntimeError):
    """A content-quality rejection, not a provider outage; never trigger provider failover."""


def editorial_quality_severity(verdict):
    """Normalize review severity with a conservative fallback for legacy verdicts."""
    if not isinstance(verdict, dict):
        return "MAJOR"
    severity = str(verdict.get("severity") or "").strip().upper()
    if severity in {"NONE", "MINOR", "MAJOR", "CRITICAL"}:
        failed = [key for key, value in verdict.items()
                  if isinstance(value, bool) and value is False]
        if severity == "NONE" and failed:
            return "MAJOR"
        return severity
    failed = [key for key, value in verdict.items()
              if isinstance(value, bool) and value is False]
    return "MAJOR" if failed else "NONE"


def editorial_quality_passes(verdict):
    """Accept harmless presentation/minor issues; repair only major or critical defects."""
    return editorial_quality_severity(verdict) in {"NONE", "MINOR"}

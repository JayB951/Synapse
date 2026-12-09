"""Shared, provider-independent editorial quality policy.

This module intentionally contains only deterministic policy decisions and the
quality rejection exception. Provider calls, persistence, and section-specific
reviewers remain in their existing modules during the behavior-preserving
extraction phase.
"""


class QualityGateError(RuntimeError):
    """A content-quality rejection, not a provider outage; never trigger provider failover."""

class SectionFormatError(QualityGateError):
    """A recoverable first-pass presentation/shape deviation for flexible sections."""


def editorial_quality_severity(verdict):
    """Normalize the five-level editorial scale; legacy MAJOR remains blocking."""
    if not isinstance(verdict, dict):
        return "HIGH"
    severity = str(verdict.get("severity") or "").strip().upper()
    aliases = {
        "NONE": "NON", "NO_ISSUE": "NON", "MAJOR": "HIGH",
        "MODERATE": "MID", "MEDIUM": "MID",
    }
    severity = aliases.get(severity, severity)
    if severity in {"NON", "MINOR", "MID", "HIGH", "CRITICAL"}:
        failed = [key for key, value in verdict.items()
                  if isinstance(value, bool) and value is False]
        if severity == "NON" and failed:
            return "HIGH"
        return severity
    failed = [key for key, value in verdict.items()
              if isinstance(value, bool) and value is False]
    return "HIGH" if failed else "NON"


def editorial_quality_passes(verdict):
    """Only HIGH and CRITICAL substantive defects block publication."""
    return editorial_quality_severity(verdict) in {"NON", "MINOR", "MID"}



def validate_manual_recovery_content(section_code, generated_content):
    """Keep structural and basic relevance safeguards while dropping style gates."""
    if not isinstance(generated_content, dict):
        raise QualityGateError("A kézi helyreállítás nem adott értelmezhető cikket.")
    title = str(generated_content.get("title") or "").strip()
    summary = str(generated_content.get("summary") or "").strip()
    body_value = generated_content.get("body")
    if section_code == "research_frontier" and not body_value:
        body_value = "\\n\\n".join(
            str(generated_content.get(key) or "").strip()
            for key in ("novelty", "challenge", "synthesis")
            if str(generated_content.get(key) or "").strip()
        )
    body = str(body_value or "").strip()
    if len(title) < 4 or len(summary) < 12:
        raise QualityGateError("A kézi helyreállítás címe vagy összefoglalója üres/túl rövid.")
    minimum_body = 18 if section_code in {"closing", "joke", "xkcd"} else 60
    if len(body) < minimum_body:
        raise QualityGateError(
            f"A kézi helyreállítás szövege nem éri el a minimális tartalmi küszöböt ({minimum_body} karakter)."
        )
    combined = (title + " " + summary + " " + body).casefold()
    placeholders = ("lorem ipsum", "insert text here", "tbd", "n/a", "cím nélkül")
    if any(marker in combined for marker in placeholders):
        raise QualityGateError("A kézi helyreállítás helyőrző szöveget tartalmaz.")
    return True


def record_quality_gate(section_code, gate_name, checks, attempt=1, reason=None, details=None):
    """Emit a machine-readable, truthful quality-gate result for WatchDog."""
    import json
    normalized = {}
    for key, value in (checks or {}).items():
        normalized[str(key)] = value if value in (True, False, None) else None
    failed = [key for key, value in normalized.items() if value is False]
    unknown = [key for key, value in normalized.items() if value is None]
    # Reviewer severity is the authoritative section-level decision. Individual
    # false flags remain visible, but MINOR findings must not be reported as a
    # blocked gate when the editorial policy explicitly accepts them.
    decision = normalized.get("reviewer_decision")
    status = (
        "failed" if decision is False else
        "passed" if decision is True else
        ("failed" if failed else ("unknown" if unknown else "passed"))
    )
    event = {
        "section_code": str(section_code), "gate_name": str(gate_name),
        "attempt": int(attempt), "status": status, "checks": normalized,
        "failed_checks": failed, "unknown_checks": unknown,
        "reason": str(reason)[:600] if reason else None,
        "details": {str(key): str(value)[:400] for key, value in (details or {}).items() if value},
    }
    print("WATCHDOG_QUALITY_GATE " + json.dumps(event, ensure_ascii=False, sort_keys=True), flush=True)
    return event


def run_quality_gate(section_code, gate_name, validator, *args, fields=(), attempt=1, **kwargs):
    """Run a deterministic gate and record aggregate-backed criterion status."""
    try:
        result = validator(*args, **kwargs)
    except Exception as error:
        record_quality_gate(
            section_code, gate_name,
            {field: None for field in fields} | {"gate_execution": False},
            attempt=attempt, reason=str(error),
        )
        raise
    record_quality_gate(
        section_code, gate_name,
        {field: True for field in fields} | {"gate_execution": True},
        attempt=attempt,
    )
    return result

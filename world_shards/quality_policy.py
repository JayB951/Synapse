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

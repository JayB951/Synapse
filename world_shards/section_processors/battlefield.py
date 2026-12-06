"""Battlefield section editorial gate."""
QUALITY_FIELDS = (
    "specific_historical_event", "date_and_location_grounded",
    "belligerents_and_objectives_clear", "military_analysis_substantive",
    "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
    "uncertainty_and_source_limits_respected", "no_invented_facts",
    "substantive_hungarian_article",
)

def review(source, generated, *, reviewer, reconcile):
    verdict = reviewer(source, generated)
    return reconcile("battlefield", source, generated, verdict, QUALITY_FIELDS)

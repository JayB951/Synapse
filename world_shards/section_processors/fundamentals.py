"""Fundamentals section editorial gate."""
QUALITY_FIELDS = (
    "one_specific_concept", "definition_accurate", "mechanism_explained",
    "worked_example_present", "misconception_addressed",
    "limits_and_applications_explained", "no_unsupported_specifics",
)

def review(source, generated, *, reviewer, reconcile):
    verdict = reviewer(source, generated)
    return reconcile("fundamentals", source, generated, verdict, QUALITY_FIELDS)

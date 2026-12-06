"""Art of the Day section editorial gate."""
QUALITY_FIELDS = (
    "source_fidelity", "artist_context_grounded", "creation_and_technique_grounded",
    "visual_analysis_responsible", "significance_explained", "specific_and_substantive",
)

def review(source, generated, *, reviewer, reconcile):
    verdict = reviewer(source, generated)
    return reconcile("art_of_the_day", source, generated, verdict, QUALITY_FIELDS)

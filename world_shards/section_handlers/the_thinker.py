"""The Thinker section editorial gate."""
QUALITY_FIELDS = (
    "specific_philosophical_subject", "central_question_explained",
    "reasoning_reconstructed", "positions_fairly_distinguished",
    "counterargument_present", "contemporary_relevance_reasoned",
    "factual_and_historical_grounding", "substantive_hungarian_article",
)

def review(source, generated, *, reviewer, reconcile):
    verdict = reviewer(source, generated)
    return reconcile("the_thinker", source, generated, verdict, QUALITY_FIELDS)

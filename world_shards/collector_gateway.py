"""Stable boundary between edition processing and source collectors.

The processor asks for candidate discovery through this module; collector
implementations remain independently replaceable and own their source-specific
HTTP, filtering, and persistence behavior.
"""


def collect_unsolved_candidates(supabase, scope_level=0):
    """Run the existing bounded Unsolved discovery pass without leaking its implementation."""
    import shards_collector_m14

    return shards_collector_m14.collect_unsolved(
        supabase,
        scope_level=scope_level,
    )

"""Canonical section catalogue for the manual World Shards Topic Studio."""

SECTIONS = (
    {"code":"agora_hungary","name":"Magyar AGORA","group":"AGORA","collector":"agora_hungary","quality_policy":"agora"},
    {"code":"agora_world","name":"Világ AGORA","group":"AGORA","collector":"agora_world","quality_policy":"agora"},
    {"code":"research_frontier","name":"Research Frontier","group":"Science","collector":"research_frontier","quality_policy":"standard"},
    {"code":"art_of_the_day","name":"Art of the Day","group":"Culture","collector":"art_of_the_day","quality_policy":"standard"},
    {"code":"what_if","name":"What If","group":"Ideas","collector":"what_if","quality_policy":"standard"},
    {"code":"vs","name":"VS","group":"Ideas","collector":"vs","quality_policy":"standard"},
    {"code":"music_of_the_day","name":"Music of the Day","group":"Culture","collector":"music_of_the_day","quality_policy":"standard"},
    {"code":"world_explorer_places","name":"World Explorer – Helyek","group":"World Explorer","collector":"world_explorer_places","quality_policy":"standard"},
    {"code":"world_explorer_life","name":"World Explorer – Élővilág","group":"World Explorer","collector":"world_explorer_life","quality_policy":"standard"},
    {"code":"world_explorer_exoplanets","name":"World Explorer – Exobolygók","group":"World Explorer","collector":"world_explorer_exoplanets","quality_policy":"standard"},
    {"code":"world_explorer_dinosaurs","name":"World Explorer – Dinoszauruszok","group":"World Explorer","collector":"restasaurus","quality_policy":"science"},
    {"code":"the_thinker","name":"The Thinker","group":"Ideas","collector":"the_thinker","quality_policy":"standard"},
    {"code":"fundamentals","name":"Alapok","group":"Learning","collector":"fundamentals","quality_policy":"standard"},
    {"code":"battlefield","name":"Battlefield","group":"History","collector":"battlefield","quality_policy":"standard"},
    {"code":"unsolved","name":"Unsolved","group":"Ideas","collector":"unsolved","quality_policy":"standard"},
    {"code":"language_of_the_day","name":"Language of the Day","group":"Culture","collector":"language_of_the_day","quality_policy":"standard"},
    {"code":"cisa_daily_challenge","name":"CISA Challenge","group":"Learning","collector":"cisa_daily_challenge","quality_policy":"standard"},
    {"code":"monster_hunt","name":"Napi szörnyvadászat","group":"Games","collector":"monster_hunt","quality_policy":"standard"},
    {"code":"captain_bridge","name":"Kapitány a hídon","group":"Games","collector":"captain_bridge","quality_policy":"standard"},
    {"code":"team_up","name":"Team UP","group":"Games","collector":"team_up","quality_policy":"standard"},
    {"code":"closing_comic","name":"Képregény","group":"Culture","collector":"closing_comic","quality_policy":"standard"},
    {"code":"closing_joke","name":"Vicc","group":"Culture","collector":"closing_joke","quality_policy":"standard"},
)
SECTION_BY_CODE = {section["code"]: section for section in SECTIONS}


def get_section(code):
    """Return one canonical section or raise ValueError for unknown codes."""
    try:
        return SECTION_BY_CODE[str(code)]
    except KeyError as exc:
        raise ValueError("Ismeretlen World Shards rovat: " + str(code)) from exc

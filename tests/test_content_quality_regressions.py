import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m13 = load_module("collector_m13", "shards_collector_m13.py")
m14 = load_module("collector_m14", "shards_collector_m14.py")
music = load_module("music_collector", "music_collector.py")
processor = load_module("edition_processor", "edition_processor.py")
builder = load_module("edition_builder", "edition_builder.py")


def page(title, extract):
    return {"title": title, "extract": extract}


def test_unsolved_builder_accepts_curated_external_isdal_case():
    case = m14.CURATED_UNSOLVED_CASES[0]
    record = m14.build_unsolved_record(case, case["search_query"])
    assert record["source_name"] == "The Norwegian American"
    assert record["source_url"] == case["source_url"]
    assert builder.is_usable_unsolved_candidate(record)


def test_unsolved_builder_rejects_broad_overviews_and_requires_open_case_evidence():
    assert not builder.is_usable_unsolved_candidate({
        "title": "The Zodiac Killer",
        "summary": "The Zodiac Killer case has already been covered in an earlier edition.",
        "body": "The identity remains unknown and the case is still unsolved.",
        "metadata": {"search_query": "historical-mysteries"},
    })
    assert not builder.is_usable_unsolved_candidate({
        "title": "History of Israel",
        "summary": "The origin of ancient Israel remains unknown to some scholars.",
        "body": "A broad overview of the history, culture and politics of the region.",
        "metadata": {"search_query": "seed-list:unsolved-historical-mysteries"},
    })
    assert builder.is_usable_unsolved_candidate({
        "title": "Mary Celeste",
        "summary": "The abandoned ship's crew disappeared.",
        "body": (
            "The fate of the crew remains unknown. The cause of the disappearance "
            "remains a mystery, and no definitive explanation has been accepted. "
            "Investigators examined the vessel, its cargo, the weather and the "
            "remaining provisions. Several explanations have been proposed over "
            "time, but none has been established as the accepted account of why "
            "the crew left the ship. The historical evidence remains inconclusive."
        ),
        "metadata": {"search_query": "direct-case-or-seed-list:unsolved-historical-mysteries"},
    })
    assert not builder.is_usable_unsolved_candidate({
        "title": "Mary Celeste",
        "summary": "A merchant ship was discovered abandoned at sea.",
        "body": "The article describes the vessel and its history.",
        "metadata": {"search_query": "direct-case-or-seed-list:unsolved-historical-mysteries"},
    })


def test_battlefield_requires_one_specific_historical_military_event():
    valid_extract = (
        "The Battle of the Bulge was a major German offensive campaign fought "
        "on the Western Front during World War II in December 1944. German forces "
        "attacked Allied positions in the Ardennes, seeking to split the Allied "
        "front and capture key road junctions. The fighting involved several "
        "armies and continued until the German offensive was halted in January 1945."
    )
    assert m13.is_valid_battle_article(page("Battle of the Bulge", valid_extract))
    assert m13.is_valid_battle_article(page(
        "D-Day",
        "The Normandy landings were the Allied amphibious landing operations "
        "on 6 June 1944 during the invasion of Normandy in World War II. "
        "Allied forces landed on five beaches in German-occupied France, "
        "establishing a foothold for the campaign in Western Europe."
    ))
    assert m13.is_valid_battle_article(page(
        "Normandy landings",
        "The Normandy landings were the Allied amphibious landing operations "
        "on 6 June 1944 during the invasion of Normandy. Allied troops landed "
        "on five beaches in German-occupied France and opened a new front. "
        "It established an Allied foothold for the campaign in Western Europe."
    ))
    assert not m13.is_valid_battle_article(page(
        "Military campaigns of World War II",
        "This article surveys military campaigns, battles and operations "
        "across the world during World War II from 1939 to 1945."
    ))
    assert not m13.is_valid_battle_article(page(
        "Operation",
        "A military operation is a coordinated action by armed forces during "
        "war. Operations may include battles, sieges and other military activity "
        "over time and across different locations."
    ))
    assert not m13.is_valid_battle_article(page(
        "The Battle of the Bulge film",
        valid_extract,
    ))
    assert not m13.is_valid_battle_article(page(
        "Battle of the Bulge",
        "A very short military event extract with no usable historical detail."
    ))


def test_battlefield_editorial_prompt_and_gate_require_grounded_analysis():
    prompt = processor.build_prompt("battlefield", {
        "title": "Battle of the Bulge",
        "summary": "A major German offensive in the Ardennes.",
        "body": "The battle took place in December 1944 on the Western Front.",
        "source_name": "Wikipedia",
        "source_language": "en",
        "metadata": {},
    })
    assert "taktikai, hadműveleti és stratégiai szintet" in prompt
    assert "ne adj hamis pontosságot" in prompt.lower()
    accepted = {
        "specific_historical_event": True,
        "date_and_location_grounded": True,
        "belligerents_and_objectives_clear": True,
        "military_analysis_substantive": True,
        "chronology_and_turning_point_clear": True,
        "outcome_and_consequences_accurate": True,
        "uncertainty_and_source_limits_respected": True,
        "no_invented_facts": True,
        "substantive_hungarian_article": True,
    }
    valid_article = {"body": "\n\n".join(
        f"Bekezdés {i}. " + ("A csata eseményei és a hadműveleti döntések részletes elemzése, "
        "a terep és az utánpótlás szerepének értékelése. " * 14)
        for i in range(5)
    )}
    assert processor.battlefield_content_passes(accepted, valid_article)
    assert processor.battlefield_content_passes(accepted, {"body": "Túl rövid."})  # length is not an editorial severity
    accepted["no_invented_facts"] = False
    assert not processor.battlefield_content_passes(accepted)
    assert not processor.battlefield_content_passes(None)


def test_battlefield_retries_only_a_contradictory_review_without_weakening_gate(monkeypatch):
    contradictory = {
        "specific_historical_event": False,
        "date_and_location_grounded": False,
        "belligerents_and_objectives_clear": False,
        "military_analysis_substantive": False,
        "chronology_and_turning_point_clear": False,
        "outcome_and_consequences_accurate": False,
        "uncertainty_and_source_limits_respected": False,
        "no_invented_facts": False,
        "substantive_hungarian_article": False,
        "severity": "MAJOR",
        "reason": (
            "Az esemény pontos, a helyszín hiteles, a felek egyértelműek, "
            "az elemzés tartalmazza a fordulópontot, az eredmény pontos, "
            "és nincs kitalált információ."
        ),
    }
    accepted = {
        "specific_historical_event": True,
        "date_and_location_grounded": True,
        "belligerents_and_objectives_clear": True,
        "military_analysis_substantive": True,
        "chronology_and_turning_point_clear": True,
        "outcome_and_consequences_accurate": True,
        "uncertainty_and_source_limits_respected": True,
        "no_invented_facts": True,
        "substantive_hungarian_article": True,
        "severity": "MINOR",
        "reason": "A cikk megfelel; csak kisebb stilisztikai finomítás indokolt.",
    }
    calls = []
    def reviewer(source, generated):
        calls.append((source, generated))
        return contradictory if len(calls) == 1 else accepted
    monkeypatch.setattr(processor, "review_battlefield_content", reviewer)

    result = processor.review_battlefield_content_with_consistency_retry(
        {"title": "Battle of Augusta"}, {"body": "Hadtörténeti elemzés"}
    )

    assert len(calls) == 2
    assert result == accepted
    assert processor.battlefield_content_passes(result, {"body": "hadtörténeti elemzés " * 360})


def test_battlefield_length_is_not_a_hard_quality_gate_when_content_is_minor():
    short = {"title": "Battle of Augusta", "body": "Rövid hadtörténeti szöveg." * 3}
    minor_verdict = {
        "specific_historical_event": True,
        "date_and_location_grounded": True,
        "belligerents_and_objectives_clear": True,
        "military_analysis_substantive": True,
        "chronology_and_turning_point_clear": True,
        "outcome_and_consequences_accurate": True,
        "uncertainty_and_source_limits_respected": True,
        "no_invented_facts": True,
        "substantive_hungarian_article": False,
        "severity": "MINOR",
        "reason": "A szöveg rövidebb a kívánatosnál, de a történeti tartalom helyes.",
    }
    assert processor.battlefield_content_passes(minor_verdict, short)
    minor_verdict["severity"] = "MAJOR"
    assert not processor.battlefield_content_passes(minor_verdict, short)


def test_battlefield_failure_details_never_emit_none_and_include_each_failed_reason():
    fields = ("specific_historical_event", "date_and_location_grounded")
    details = processor.review_failure_details(
        {
            "specific_historical_event": False,
            "date_and_location_grounded": False,
            "reason": None,
            "criterion_diagnostics": {
                "specific_historical_event": "A cikk általános hadjáratot ír le, nem egyetlen csatát.",
                "date_and_location_grounded": "A pontos dátum és helyszín hiányzik.",
            },
        },
        fields,
        {"body": "Rövid cikk " * 20},
    )
    assert "nem egyetlen csatát" in details
    assert "pontos dátum és helyszín hiányzik" in details
    assert "None" not in details


def test_battlefield_quality_gate_still_rejects_major_and_critical():
    accepted = {
        "specific_historical_event": True,
        "date_and_location_grounded": True,
        "belligerents_and_objectives_clear": True,
        "military_analysis_substantive": True,
        "chronology_and_turning_point_clear": True,
        "outcome_and_consequences_accurate": True,
        "uncertainty_and_source_limits_respected": True,
        "no_invented_facts": True,
        "substantive_hungarian_article": True,
        "reason": "A cikk megfelel.",
    }
    for severity in ("MAJOR", "CRITICAL"):
        assert not processor.battlefield_content_passes(
            {**accepted, "severity": severity},
            {"body": "Részletes hadtörténeti cikk. " * 360},
        )


def test_fundamentals_requires_a_concrete_concept():
    assert m13.is_valid_fundamentals_article(page(
        "Conservation of energy",
        "In physics, conservation of energy is the principle that the total "
        "energy of an isolated system remains constant. This conservation law "
        "provides a powerful constraint when analyzing physical processes, "
        "including motion, heat transfer and transformations between energy forms. "
        "It allows predictions to be checked against a quantity that remains "
        "constant even when energy changes from one form to another."
    ))
    assert not m13.is_valid_fundamentals_article(page(
        "Physics",
        "Physics is the natural science that studies matter, its motion and behavior."
    ))


def test_world_explorer_requires_a_specific_mappable_geographic_place():
    valid_place = page(
        "Lake Baikal",
        "Lake Baikal is a rift lake in southern Siberia, Russia. It is the "
        "deepest lake in the world and contains a remarkable volume of fresh water. "
        "The lake is surrounded by mountain ranges and has a unique ecosystem. "
        "Its age, depth and biodiversity make it an important natural landmark.",
    )
    valid_place["coordinates"] = [{"lat": 53.5, "lon": 108.0}]
    assert m13.is_valid_world_explorer_article(valid_place)

    no_coordinates = dict(valid_place)
    no_coordinates.pop("coordinates")
    assert not m13.is_valid_world_explorer_article(no_coordinates)

    broad_topic = page(
        "National parks",
        "National parks are protected areas established to conserve landscapes, "
        "wildlife and natural resources. They exist in many countries and vary "
        "greatly in size, ecology and management. Some contain mountains, rivers "
        "and forests, while others protect deserts or coastal environments.",
    )
    broad_topic["coordinates"] = [{"lat": 0, "lon": 0}]
    assert not m13.is_valid_world_explorer_article(broad_topic)

    non_geographic = page(
        "World Heritage",
        "World Heritage is a designation for places of outstanding cultural or "
        "natural importance. The programme identifies sites around the world and "
        "supports their preservation for future generations. It includes many "
        "different categories of cultural and natural significance.",
    )
    non_geographic["coordinates"] = [{"lat": 10, "lon": 10}]
    assert not m13.is_valid_world_explorer_article(non_geographic)

    invalid_coordinates = dict(valid_place)
    invalid_coordinates["coordinates"] = [{"lat": 120, "lon": 108}]
    assert not m13.is_valid_world_explorer_article(invalid_coordinates)


def test_unsolved_requires_a_specific_case_not_a_general_mystery_topic():
    assert m14.is_unsolved_candidate(page(
        "The Wow! signal",
        "The Wow! signal is a strong narrowband radio signal detected in 1977. "
        "Its origin remains unexplained and it has not been observed again. "
        "Researchers have considered several possible explanations, but none has "
        "been confirmed by later observations or independent evidence."
    ))
    assert not m14.is_unsolved_candidate(page(
        "Historical mysteries",
        "Historical mysteries have fascinated people for centuries. "
        "Many events, objects and people from the past remain debated. "
        "The phrase covers a wide range of subjects rather than one identifiable "
        "case with a specific unresolved question."
    ))
    assert not m14.is_unsolved_candidate(page(
        "A general history article",
        "The identity of one minor participant is unknown, but the subject "
        "of this article is otherwise well documented and resolved. "
        "The available evidence establishes the broader historical context, "
        "and the article does not identify a continuing mystery about the event."
    ))


def test_unsolved_specificity_regex_accepts_question_form_and_excludes_generic_titles():
    question_extract = (
        "Who was responsible for the disappearance of the expedition? "
        "The available records do not establish the identity of the people involved. "
        "Several explanations have been proposed, but the surviving evidence is "
        "incomplete and no account has been confirmed. "
    ) * 2
    assert m14.is_unsolved_candidate(page(
        "Unsolved expedition identity",
        question_extract,
    ))

    generic_extract = (
        "The cause remains unknown, and researchers continue to debate the evidence. "
        "Several interpretations have been proposed, but none has been confirmed. "
    ) * 3
    assert not m14.is_unsolved_candidate(page(
        "Historical: Mysteries",
        generic_extract,
    ))


def test_unsolved_collection_searches_fallback_queries_until_daily_quota(monkeypatch):
    queries = ["primary query", "fallback query", "last query"]
    monkeypatch.setattr(m14, "get_daily_unsolved_queries", lambda: queries)
    monkeypatch.setattr(m14, "fetch_unsolved_seed_list_pages", lambda: [])
    monkeypatch.setattr(m14, "fetch_direct_unsolved_case_pages", lambda: [])
    monkeypatch.setattr(m14, "CURATED_UNSOLVED_CASES", [])
    page_text = (
        "The Wow! signal is a strong narrowband radio signal detected in 1977. "
        "Its origin remains unexplained and it has not been observed again. "
        "Researchers have considered several possible explanations, but none has "
        "been confirmed by later observations or independent evidence."
    )
    calls = []
    saved = []

    def fake_fetch(query):
        calls.append(query)
        if query == "primary query":
            return [page("The Wow! signal", page_text)]
        if query == "fallback query":
            return [
                page("The Wow! signal", page_text),
                page("The Somerton Man", (
                    "The Somerton Man was an unidentified man found dead in 1948. "
                    "The Somerton Man case remains unsolved and has prompted questions about "
                    "his identity and the circumstances of his death. "
                ) * 2),
            ]
        return []

    monkeypatch.setattr(m14, "fetch_wikipedia_pages", fake_fetch)
    monkeypatch.setattr(m14, "content_exists_by_url", lambda db, url: False)
    monkeypatch.setattr(m14, "save_record", lambda db, record: saved.append(record))
    monkeypatch.setattr(m14, "UNSOLVED_LIMIT", 2)

    result = m14.collect_unsolved(object())

    assert calls == ["primary query", "fallback query"]
    assert result["saved"] == 2
    assert result["queries_checked"] == 2
    assert len({record["source_url"] for record in saved}) == 2


def test_unsolved_collector_raises_only_when_every_query_fails(monkeypatch):
    monkeypatch.setattr(m14, "get_daily_unsolved_queries", lambda: ["one", "two"])
    monkeypatch.setattr(m14, "fetch_unsolved_seed_list_pages", lambda: [])
    monkeypatch.setattr(m14, "fetch_direct_unsolved_case_pages", lambda: [])
    monkeypatch.setattr(m14, "CURATED_UNSOLVED_CASES", [])
    monkeypatch.setattr(
        m14, "fetch_wikipedia_pages",
        lambda query: (_ for _ in ()).throw(RuntimeError("network unavailable")),
    )
    import pytest
    with pytest.raises(RuntimeError, match="all 2 Wikipedia queries failed"):
        m14.collect_unsolved(object())


def test_unsolved_ai_verdict_requires_well_typed_complete_decision():
    valid = {
        "specific_case": True,
        "one_clear_open_question": True,
        "still_unresolved": True,
        "thought_provoking": True,
        "question": "What caused the signal?",
        "reason": "A specific unresolved case.",
    }
    paragraph = " ".join(["bizonyított körülmény"] * 32)
    article = {"body": paragraph + "\n\n" + paragraph}
    assert processor.unsolved_content_passes(valid, article)
    assert not processor.unsolved_content_passes([], article)
    assert not processor.unsolved_content_passes({**valid, "question": None}, article)
    assert not processor.unsolved_content_passes({**valid, "still_unresolved": False}, article)
    assert not processor.unsolved_content_passes(valid, {"body": "Egy bekezdés."})
    assert processor.unsolved_rejection_reason([]).startswith("A cikk nem")


def test_joke_record_has_a_valid_id_range_source_and_full_two_part_body():
    record = m14.build_joke_record({
        "id": 42,
        "category": "Programming",
        "type": "twopart",
        "setup": "Why did the programmer quit?",
        "delivery": "Because they didn't get arrays.",
    })
    assert "idRange=42-42" in record["source_url"]
    assert "Why did the programmer quit?" in record["body"]
    assert "Because they didn't get arrays." in record["body"]


def test_world_explorer_prompt_requires_specific_grounded_geography():
    prompt = processor.build_prompt("world_explorer", {
        "title": "Lake Baikal",
        "summary": "A rift lake in southern Siberia.",
        "body": "Lake Baikal is the world's deepest lake and a major freshwater ecosystem.",
        "section_code": "world_explorer",
        "source_name": "Wikipedia",
        "source_language": "en",
        "metadata": {"coordinates": {"latitude": 53.5, "longitude": 108.0}},
    })
    assert "ország, régió" in prompt
    assert "Ne találj ki koordinátát" in prompt
    assert "Koordináták (forrásmetaadat)" in prompt
    assert "53.5" in prompt and "108.0" in prompt


def test_joke_prompt_explicitly_preserves_the_punchline():
    prompt = processor.build_prompt("closing", {
        "title": "Why did the programmer quit?",
        "summary": "Why did the programmer quit?",
        "body": "Why did the programmer quit?\n\nBecause they didn't get arrays.",
        "source_name": "JokeAPI",
        "source_url": "https://v2.jokeapi.dev/joke/Any?idRange=42-42",
        "source_language": "en",
        "metadata": {"source_provider": "JokeAPI", "joke_id": 42, "joke_type": "twopart"},
    })
    assert "CSATTANÓT" in prompt
    assert "teljes vicc" in prompt.lower()



def test_joke_record_rejects_missing_id_and_uses_stable_id_source():
    assert m14.build_joke_record({
        "category": "Misc",
        "type": "single",
        "joke": "A complete joke.",
    }) is None
    record = m14.build_joke_record({
        "id": 314,
        "category": "Misc",
        "type": "single",
        "joke": "A complete joke.",
    })
    assert record["source_url"].endswith("idRange=314-314")
    assert record["metadata"]["joke_id"] == 314


def test_joke_candidate_selection_prefers_less_recently_used_category():
    candidates = [
        {"metadata": {"joke_id": 1, "category": "Programming"}, "title": "A"},
        {"metadata": {"joke_id": 2, "category": "Misc"}, "title": "B"},
        {"metadata": {"joke_id": 3, "category": "Dark"}, "title": "C"},
    ]
    chosen = builder.choose_joke_candidate(
        candidates,
        recent_categories=["Programming", "Programming", "Misc"],
    )
    assert chosen["title"] == "C"


def test_joke_translation_review_requires_natural_complete_punchline():
    source = {
        "metadata": {"joke_type": "twopart"},
    }
    generated = {
        "title": "Programozói felmondás",
        "summary": "Egy technikai félreértés története",
        "body": "Miért mondott fel a programozó?\n\nMert nem kapott tömböket.",
    }
    accepted = {
        "complete": True,
        "meaning_preserved": True,
        "punchline_preserved": True,
        "natural_hungarian": True,
        "joke_logic_preserved": True,
        "reason": "A felvezetés és a csattanó kapcsolata megmaradt.",
    }
    assert processor.joke_translation_passes(source, generated, accepted)
    accepted["punchline_preserved"] = False
    assert not processor.joke_translation_passes(source, generated, accepted)
    accepted["punchline_preserved"] = True
    generated["body"] = "Miért mondott fel a programozó? Mert nem kapott tömböket."
    assert processor.joke_translation_passes(source, generated, accepted)
    assert len(generated["body"].splitlines()) == 3


def test_joke_prompt_requests_humor_adaptation_and_non_repeating_teaser():
    prompt = processor.build_prompt("closing", {
        "title": "Why did the programmer quit?",
        "summary": "Why did the programmer quit?",
        "body": "Why did the programmer quit?\n\nBecause they didn't get arrays.",
        "source_name": "JokeAPI",
        "source_url": "https://v2.jokeapi.dev/joke/Any?idRange=42-42",
        "source_language": "en",
        "metadata": {"source_provider": "JokeAPI", "joke_id": 42, "joke_type": "twopart"},
    })
    assert "természetes" in prompt.lower()
    assert "ne ismételje" in prompt.lower()
    assert "setup" in prompt.lower()
    assert "delivery" in prompt.lower()
    assert "külön mezőbe" in prompt.lower()

def test_music_picker_can_exclude_recent_tracks():
    topic = {"title": "The Bulge campaign", "summary": "Battle of the Bulge"}
    tracks = [
        {"trackId": 1, "trackName": "Bulge", "artistName": "Artist",
         "collectionName": "The Bulge", "primaryGenreName": "Rock", "trackViewUrl": "https://example.com/1"},
        {"trackId": 2, "trackName": "Bulge", "artistName": "Artist",
         "collectionName": "The Bulge", "primaryGenreName": "Rock", "trackViewUrl": "https://example.com/2"},
    ]
    chosen = music.choose_best_track(tracks, [topic], excluded_track_ids={"1"})
    assert chosen is not None
    assert chosen["track"]["trackId"] == 2


def test_the_thinker_collector_accepts_specific_philosophical_problems_only():
    assert m13.is_valid_thinker_article(page(
        "The Trolley Problem",
        "The trolley problem is a thought experiment in ethics. It asks whether "
        "one may redirect a runaway trolley to kill one person rather than five. "
        "The case is used in moral philosophy to examine consequentialist and "
        "deontological reasoning, including the distinction between doing and allowing harm. "
        "It remains a central example in debates about moral responsibility and the "
        "limits of outcome-based decision making."
    ))
    assert m13.is_valid_thinker_article(page(
        "The Ship of Theseus",
        "The ship of Theseus is a thought experiment about identity and persistence. "
        "It is discussed in metaphysics and philosophy, asking whether an object "
        "that has had all its parts replaced remains the same object. The example "
        "tests whether identity depends on material continuity or on something else."
    ))
    assert not m13.is_valid_thinker_article(page(
        "Plato",
        "Plato was an ancient Greek philosopher who founded the Academy and wrote "
        "philosophical dialogues. His life and works influenced Western philosophy. "
        "He is widely discussed in accounts of ancient Greek thought and the history "
        "of political philosophy, metaphysics and epistemology."
    ))
    assert not m13.is_valid_thinker_article(page(
        "History of Philosophy",
        "The history of philosophy is the study of philosophical ideas across "
        "different periods, traditions and thinkers. It examines the development "
        "of philosophical schools, methods, texts and debates across world history. "
        "It is a broad historical field rather than one specific philosophical problem."

    ))
    assert not m13.is_valid_thinker_article(page(
        "The Theory of Everything",
        "The theory of everything is a hypothetical framework in physics that "
        "would explain all fundamental interactions and particles. It is a goal "
        "in theoretical physics, seeking a unified description of the forces of nature "
        "and the basic constituents of matter."
    ))


def test_the_thinker_prompt_requires_argument_counterargument_and_grounding():
    prompt = processor.build_prompt("the_thinker", {
        "title": "The Trolley Problem",
        "summary": "A moral thought experiment.",
        "body": (
            "The trolley problem is a thought experiment in ethics. It asks "
            "whether one may redirect a runaway trolley to kill one person "
            "rather than five. Philosophers use it to examine moral reasoning."
        ),
        "source_name": "Wikipedia",
        "source_url": "https://en.wikipedia.org/wiki/Trolley_problem",
        "source_language": "en",
        "metadata": {},
    })
    assert "legerősebb releváns ellenérvet" in prompt
    assert "Ne találj ki idézetet" in prompt
    assert "rugalmas bekezdéstagolással" in prompt


def test_the_thinker_editorial_gate_requires_every_quality_dimension():
    accepted = {
        "specific_philosophical_subject": True,
        "central_question_explained": True,
        "reasoning_reconstructed": True,
        "positions_fairly_distinguished": True,
        "counterargument_present": True,
        "contemporary_relevance_reasoned": True,
        "factual_and_historical_grounding": True,
        "substantive_hungarian_article": True,
    }
    assert processor.thinker_content_passes(accepted)
    valid_article = {"body": "\n\n".join(
        f"Bekezdés {index}. " + ("A filozófiai érvelés és az ellenérv részletes kibontása. " * 2)
        for index in range(5)
    )}
    assert processor.thinker_content_passes(accepted, valid_article)
    shorter_layout = {"body": "\n\n".join(
        f"Bekezdés {index}. " + ("A filozófiai érvelés és az ellenérv részletes kibontása. " * 2)
        for index in range(4)
    )}
    assert processor.thinker_content_passes(accepted, shorter_layout)
    assert not processor.thinker_content_passes(accepted, {"body": "Rövid."})
    accepted["counterargument_present"] = False
    assert not processor.thinker_content_passes(accepted)
    assert not processor.thinker_content_passes(None)




def test_fundamentals_validator_accepts_named_concepts_beyond_old_keyword_list():
    assert m13.is_valid_fundamentals_article(page(
        "Bayes' theorem",
        "Bayes' theorem is a mathematical rule for updating the probability of a hypothesis "
        "when new evidence becomes available. It relates prior probability, the likelihood "
        "of evidence under the hypothesis, and posterior probability. The theorem is widely "
        "used in statistics, medicine, machine learning and scientific reasoning."
    ))
    assert m13.is_valid_fundamentals_article(page(
        "Mitosis",
        "Mitosis is the process by which a eukaryotic cell divides its nucleus into two "
        "genetically identical nuclei. It is part of the cell cycle and supports growth, "
        "tissue repair and asexual reproduction in many organisms. "
        "The process is carefully regulated so that the genetic material is distributed reliably."
    ))
    assert not m13.is_valid_fundamentals_article(page(
        "History of Physics",
        "The history of physics is the study of the development of ideas about nature. " * 8
    ))


def test_fundamentals_collector_uses_fallback_queries_until_quota(monkeypatch):
    queries = ["first", "fallback", "last"]
    monkeypatch.setattr(m13, "ITEMS_PER_SECTION", 2)
    monkeypatch.setattr(m13, "fetch_wikipedia_pages", lambda query: (
        [page("Conservation of energy", (
            "Conservation of energy is the principle that the total energy of an isolated "
            "system remains constant. It constrains physical processes and transformations "
            "between forms of energy, including motion and heat transfer. "
            "The principle is used to test whether an explanation of a physical process is consistent."
        ))] if query == "first" else
        [page("Conservation of energy", (
            "Conservation of energy is the principle that the total energy of an isolated "
            "system remains constant. It constrains physical processes and transformations "
            "between forms of energy, including motion and heat transfer. "
            "The principle is used to test whether an explanation of a physical process is consistent."
        )), page("Bayes' theorem", (
            "Bayes' theorem is a mathematical rule for updating the probability of a "
            "hypothesis when new evidence becomes available. It relates prior probability, "
            "the likelihood of evidence under the hypothesis, and posterior probability. "
            "The rule is used to update an initial estimate when new observations are available."
        ))]
    ))
    monkeypatch.setattr(m13, "get_existing_content", lambda db, url: None)
    saved = []
    class FakeTable:
        def insert(self, record):
            saved.append(record)
            return self
        def execute(self):
            return type("Response", (), {"data": []})()
    class FakeDB:
        def table(self, name):
            return FakeTable()
    monkeypatch.setattr(m13, "build_record", lambda section, candidate, query: {
        "source_url": "https://example.org/" + candidate["title"].replace(" ", "-"),
        "title": candidate["title"],
    })
    monkeypatch.setattr(m13, "date", type("FakeDate", (), {"today": staticmethod(lambda: type("D", (), {"toordinal": lambda self: 0})())}))
    monkeypatch.setattr(m13, "SECTION_CONFIG", {
        **m13.SECTION_CONFIG,
        "fundamentals": {"name": "Fundamentals", "queries": queries},
    })
    result = m13.collect_fundamentals(FakeDB())
    assert result["saved"] == 2
    assert result["queries_checked"] == 2
    assert [row["title"] for row in saved] == ["Conservation of energy", "Bayes' theorem"]


def test_fundamentals_editorial_gate_requires_teaching_dimensions():
    verdict = {
        "one_specific_concept": True,
        "definition_accurate": True,
        "mechanism_explained": True,
        "worked_example_present": True,
        "misconception_addressed": True,
        "limits_and_applications_explained": True,
        "no_unsupported_specifics": True,
        "reason": "",
    }
    article = {"body": "\n\n".join(("A" * 300 for _ in range(5)))}
    assert processor.fundamentals_content_passes(verdict, article)
    assert not processor.fundamentals_content_passes({**verdict, "worked_example_present": False}, article)
    assert not processor.fundamentals_content_passes(verdict, {"body": "Rövid."})
    assert not processor.fundamentals_content_passes([], article)


def test_unsolved_accepts_real_cases_with_common_unresolved_wording():
    assert m14.is_unsolved_candidate(page(
        "Roanoke Colony",
        (
            "The Roanoke Colony was an English settlement established in 1587. "
            "When a relief expedition returned, the colonists had disappeared. "
            "Their fate remains unknown, and no accepted explanation has been confirmed. "
            "The surviving evidence is limited and several explanations have been proposed. "
        ) * 2,
    ))
    assert m14.is_unsolved_candidate(page(
        "Mary Celeste",
        (
            "The Mary Celeste was discovered abandoned in the Atlantic Ocean in 1872. "
            "The crew had vanished, while the vessel remained seaworthy. "
            "The fate of the crew is still unknown and the reason for the abandonment "
            "has never been established. Several explanations remain disputed. "
        ) * 2,
    ))


def test_unsolved_still_rejects_broad_science_and_general_history():
    assert not m14.is_unsolved_candidate(page(
        "Modern physics",
        (
            "Many questions in modern physics remain unresolved. "
            "Researchers continue to investigate several open problems, and no single "
            "theory explains every observation. "
        ) * 4,
    ))
    assert not m14.is_unsolved_candidate(page(
        "A general history article",
        (
            "The identity of one minor participant is unknown, but the subject "
            "of this article is otherwise well documented and resolved. "
            "The available evidence establishes the broader historical context. "
        ) * 3,
    ))


def test_joke_translation_validation_does_not_depend_on_a_second_ai_verdict():
    source = {"metadata": {"joke_type": "twopart", "joke_id": 42}}
    generated = {
        "title": "A programozó felmond",
        "summary": "Egy rövid technikai szóvicc.",
        "body": "Miért mondott fel a programozó?\n\nMert nem kapott tömböket.",
    }
    assert processor.validate_joke_translation(source, generated)
    generated["body"] = "Miért mondott fel a programozó? Mert nem kapott tömböket."
    assert processor.validate_joke_translation(source, generated)
    assert len(generated["body"].splitlines()) == 3


def test_unsolved_rejects_abstract_math_problem_classes_as_daily_mysteries():
    assert not m14.is_unsolved_candidate(page(
        "Yang-Mills existence and mass gap",
        (
            "The Yang-Mills existence and mass gap problem is a mathematical problem "
            "in quantum field theory. It asks for a rigorous proof of a mass gap in "
            "a particular class of theories. It is one of the Millennium Prize Problems. "
        ) * 3,
    ))



def test_twopart_joke_parser_combines_structured_setup_and_delivery():
    source = {
        "metadata": {
            "source_provider": "JokeAPI",
            "joke_id": 42,
            "joke_type": "twopart",
        }
    }
    raw = (
        '{"title":"Programozói felmondás",'
        '"summary":"Egy rövid technikai szóvicc.",'
        '"setup":"Miért mondott fel a programozó? Mert nem kapott tömböket.",'
        '"delivery":"A csattanó teljes magyar fordítása."}'
    )
    parsed = processor.parse_generated_content(raw, section_code="closing", source=source)
    assert parsed["body"] == (
        "Miért mondott fel a programozó? Mert nem kapott tömböket.\n\n"
        "A csattanó teljes magyar fordítása."
    )

def test_unsolved_candidate_filters_reject_abstract_math_even_if_stored_as_candidate():
    candidate = {
        "title": "Navier–Stokes existence and smoothness",
        "body": "A" * 300,
        "metadata": {"search_query": "unsolved problems in physics"},
    }
    assert not processor.is_usable_unsolved_candidate(candidate)
    assert not builder.is_usable_unsolved_candidate(candidate)


def test_unsolved_candidate_filters_keep_specific_real_world_cases():
    candidate = {
        "title": "Malaysia Airlines Flight 370",
        "body": "The aircraft disappeared from radar with passengers and crew aboard. " * 8,
        "metadata": {"search_query": "unsolved disappearance named person ship aircraft"},
    }
    assert processor.is_usable_unsolved_candidate(candidate)
    assert builder.is_usable_unsolved_candidate(candidate)

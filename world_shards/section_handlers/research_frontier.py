"""Research Frontier's structured editorial quality gate."""
from world_shards.editorial_quality import editorial_sentence_count
from world_shards.quality_policy import QualityGateError, SectionFormatError

QUALITY_FIELDS = ("significance_one_sentence", "novelty_four_to_five_sentences",
                  "challenge_one_to_three_sentences", "synthesis_one_sentence",
                  "all_fields_substantive")

def validate(source, generated, allow_format_deviation=False):
    fields = ("summary", "novelty", "challenge", "synthesis")
    values = {key: " ".join(str(generated.get(key) or "").split()) for key in fields}
    missing = [key for key, value in values.items() if not value]
    counts = {key: editorial_sentence_count(value) for key, value in values.items()}
    if missing:
        raise QualityGateError("Research Frontier minőségi kapu: hiányzó mezők: " + ", ".join(missing))
    if allow_format_deviation:
        if len(values["novelty"]) < 45 or len(values["challenge"]) < 18 or len(values["synthesis"]) < 18:
            raise QualityGateError("Research Frontier második generálása: valamelyik elemzés tartalmilag túl rövid.")
        return True
    failures = []
    if counts["summary"] != 1: failures.append("a jelentőség összefoglalója nem pontosan egy mondat")
    if not 4 <= counts["novelty"] <= 5: failures.append("az újdonság nem 4–5 mondat")
    if not 1 <= counts["challenge"] <= 3: failures.append("a kritika nem 1–3 mondat")
    if counts["synthesis"] != 1: failures.append("a szintézis nem pontosan egy mondat")
    if len(values["novelty"]) < 80 or len(values["challenge"]) < 35 or len(values["synthesis"]) < 25:
        failures.append("egy vagy több elemzés túl rövid")
    if failures:
        raise SectionFormatError("Research Frontier formai kapu: " + "; ".join(failures))
    return True

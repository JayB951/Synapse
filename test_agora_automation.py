import unittest

from unittest.mock import patch

from agora_automation import _long_form_ok, retry_stage


class AutomatedAgoraQualityTests(unittest.TestCase):
    def test_four_compound_sentences_and_minimum_length_pass(self):
        text = (
            "A politikai intézmények működését a hatalmi viszonyok felől értelmezi, mert a válságok idején "
            "különösen láthatóvá válik, hogy a szabályok mennyire korlátozzák a vezetőket. "
            "A közösség biztonsága nem pusztán a döntéshozók szándékától függ, hanem attól is, "
            "hogy az intézmények képesek-e ellenőrizni egymást. "
            "Amikor a felelősségi körök világosak, a hibák feltárása gyorsabbá válik, "
            "és a közbizalom is könnyebben helyreáll. "
            "Ezért a történelmi tanulság az, hogy a rend tartósságát nem az erő, "
            "hanem az elszámoltatható intézményrendszer biztosítja."
        )
        self.assertTrue(_long_form_ok(text))

    def test_short_commentary_is_rejected(self):
        self.assertFalse(_long_form_ok("A történelmi tanulság fontos."))

    def test_concise_multi_sentence_commentary_is_accepted(self):
        self.assertTrue(_long_form_ok(
            "A döntés a hatalmi egyensúlyt érinti, mert új mozgásteret ad a végrehajtó szereplőknek. "
            "A valódi kérdés az, ki ellenőrzi ezt a többlethatalmat a következő hónapokban, és milyen eszközökkel."
        ))

    def test_retry_stage_recovers_after_transient_failure(self):
        attempts = []

        def unstable_operation():
            attempts.append(len(attempts) + 1)
            if len(attempts) == 1:
                raise TimeoutError("temporary API timeout")
            return "recovered"

        with patch("agora_automation.time.sleep"):
            result = retry_stage("teszt rovat", unstable_operation, attempts=3)

        self.assertEqual(result, "recovered")
        self.assertEqual(len(attempts), 2)


if __name__ == "__main__":
    unittest.main()

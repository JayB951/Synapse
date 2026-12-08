import unittest

from agora_editorial_qa import _debate_engages_both, _position_ok


class AgoraEditorialQualityTests(unittest.TestCase):
    def test_debate_must_engage_both_actual_arguments(self):
        briefs = [
            {"position": "A központosítás stabilitást ad, és gyorsabb döntéshozatalt tesz lehetővé."},
            {"position": "A független ellenőrzés korlátozza a hatalmat, és védi az érintetteket."},
        ]
        verdict = (
            "A központosítás valóban gyorsíthatja a döntéshozatalt, viszont a független "
            "ellenőrzés nélkül a hatalom korlátlanná válhat, és sérülhetnek az érintettek jogai."
        )
        self.assertTrue(_debate_engages_both(verdict, briefs))

    def test_generic_debate_closing_is_rejected(self):
        briefs = [
            {"position": "A központosítás stabilitást ad, és gyorsabb döntéshozatalt tesz lehetővé."},
            {"position": "A független ellenőrzés korlátozza a hatalmat, és védi az érintetteket."},
        ]
        self.assertFalse(
            _debate_engages_both(
                "Mindkét álláspont fontos tanulságokat hordoz, és a kérdés további mérlegelést igényel.",
                briefs,
            )
        )

    def test_position_requires_four_or_five_coherent_sentences(self):
        text = (
            "A központosítás gyorsabb döntést tesz lehetővé, ezért válság idején valódi előnyt jelenthet. "
            "Ez az előny azonban csak akkor tartható fenn, ha a döntéshozó felelőssége és hatásköre világos. "
            "A konkrét intézkedés ezért nemcsak a hatékonyságot, hanem az ellenőrzés lehetőségét is alapvetően érinti. "
            "A végrehajtás eredményét nyilvános, ellenőrizhető adatokkal kell alátámasztani, különben a siker állítása nem bizonyítható. "
            "A felelősségi viszonyokat már a döntés meghozatalakor egyértelműen rögzíteni kell."
        )
        self.assertTrue(_position_ok(text))
        self.assertFalse(_position_ok("Rövid, általános állítás. Még egy mondat."))


if __name__ == "__main__":
    unittest.main()

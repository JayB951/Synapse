import unittest
import vs_collector
class VSCollectorTests(unittest.TestCase):
 def test_rotation_excludes_used(self):
  a=vs_collector.choose_duel("2026-12-03"); b=vs_collector.choose_duel("2026-12-04",{a["key"]}); self.assertNotEqual(a["key"],b["key"])
 def test_requires_four_beats(self):
  x={"why_interesting":"Taktikai eltérés.","encounter_beats":["A","B","C","D"],"closing_question":"Ki nyerne?"}; self.assertIs(vs_collector.validate_duel_result(x),x)
  with self.assertRaises(RuntimeError): vs_collector.validate_duel_result({**x,"encounter_beats":["A","B"]})
 def test_short_first_pass_reaches_section_quality_recovery(self):
  x={"why_interesting":"Taktikai eltérés.","encounter_beats":["Első lépés.","Ellenlépés."],"closing_question":"Ki nyerne?"}
  with self.assertRaises(RuntimeError): vs_collector.validate_duel_result(x)
  self.assertIs(vs_collector.validate_duel_result(x, allow_format_deviation=True),x)
  record=vs_collector.build_record("2026-12-03",vs_collector.DUELS[0],x,{"provider":"gemini"})
  self.assertIn("Ellenlépés.",record["body"])
 def test_rejects_winner(self):
  x={"why_interesting":"Érdekes.","encounter_beats":["A","B","C","D"],"closing_question":"Ki nyerne?","winner":"Batman"}
  with self.assertRaisesRegex(RuntimeError,"győztest"): vs_collector.validate_duel_result(x)
 def test_record_has_versions_and_no_winner(self):
  d=vs_collector.DUELS[0]; g={"why_interesting":"Taktika számít.","encounter_beats":["A","B","C","D"],"closing_question":"Te kire fogadnál?"}; r=vs_collector.build_record("2026-12-03",d,g,{"provider":"offline"})
  self.assertEqual(r["section_code"],"vs"); self.assertEqual(r["metadata"]["fighter_a_version"],d["av"]); self.assertNotIn("winner",r["metadata"]); self.assertIn("NYITOTT KÉRDÉS",r["body"])
if __name__=="__main__": unittest.main()

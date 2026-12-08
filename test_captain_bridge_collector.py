import unittest
import captain_bridge_collector
class CaptainBridgeTests(unittest.TestCase):
 def test_rotation_excludes_used(self):
  a=captain_bridge_collector.choose_scenario("2026-12-03"); b=captain_bridge_collector.choose_scenario("2026-12-04",{a["key"]}); self.assertNotEqual(a["key"],b["key"])
 def test_requires_two_decisions(self):
  x={"title":"Visszaszámlálás","situation":"Helyzet. "*20,"first_decision":"A kapitány két lehetőség között mérlegel: azonnal lezárja a szektort, vagy előbb további adatokat gyűjt. "*8,"twist":"Új szenzoradat érkezik, amely mindkét lehetőség kockázatát növeli. "*8,"second_decision":"Második döntés. "*20,"closing_question":"Ön a kapitány. Mi a parancsa?"}; self.assertIs(captain_bridge_collector.validate_story(x),x)
  with self.assertRaises(RuntimeError): captain_bridge_collector.validate_story({**x,"second_decision":""})
 def test_rejects_first_decision_that_already_commits_the_captain(self):
  x={"title":"Visszaszámlálás","situation":"Helyzet. "*20,"first_decision":"A kapitány úgy döntött, hogy lezárja a szektort.","twist":"Új adat érkezik. "*20,"second_decision":"Második döntés. "*20,"closing_question":"Ön a kapitány. Mi a parancsa?"}
  with self.assertRaisesRegex(RuntimeError,"első döntési pont"):
   captain_bridge_collector.validate_story(x)
 def test_rejects_twist_that_assumes_first_choice_was_executed(self):
  x={"title":"Visszaszámlálás","situation":"Helyzet. "*20,"first_decision":"Azonnal lezárni a szektort, vagy további adatokat gyűjteni? "*8,"twist":"A választott megoldás után új adat érkezik. "*8,"second_decision":"Második döntés. "*20,"closing_question":"Ön a kapitány. Mi a parancsa?"}
  with self.assertRaisesRegex(RuntimeError,"fordulat"):
   captain_bridge_collector.validate_story(x)
 def test_record_keeps_decisions_separate(self):
  s=captain_bridge_collector.SCENARIOS[0]; g={"title":"Jeladó","situation":"Helyzet. "*20,"first_decision":"A kapitány két lehetőség között mérlegel: azonnal beavatkozik, vagy további adatokat gyűjt. "*8,"twist":"Új szenzoradat érkezik, amely mindkét lehetőség kockázatát növeli. "*8,"second_decision":"Második döntés. "*20,"closing_question":"Ön a kapitány. Mi a parancsa?"}; r=captain_bridge_collector.build_record("2026-12-03",s,g,{"provider":"offline"})
  self.assertEqual(r["section_code"],"captain_bridge"); self.assertEqual(r["metadata"]["first_decision"],g["first_decision"]); self.assertEqual(r["metadata"]["second_decision"],g["second_decision"]); self.assertIn("MÁSODIK DÖNTÉSI PONT",r["body"])
if __name__=="__main__": unittest.main()

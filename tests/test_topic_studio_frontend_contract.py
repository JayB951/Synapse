import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class IdCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)


class TopicStudioFrontendContractTests(unittest.TestCase):
    def test_javascript_id_selectors_exist_in_html(self):
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "frontend" / "topic-studio.js").read_text(encoding="utf-8")
        parser = IdCollector()
        parser.feed(html)
        selectors = set(re.findall(r'\$\(["\']#([A-Za-z0-9_-]+)["\']\)', js))
        self.assertTrue(selectors)
        self.assertEqual(selectors - parser.ids, set())

    def test_frontend_catalogue_and_edge_function_have_same_22_sections(self):
        catalogue = json.loads((ROOT / "frontend" / "sections.json").read_text(encoding="utf-8"))
        edge = (ROOT / "supabase" / "functions" / "manual-topic-studio" / "index.ts").read_text(encoding="utf-8")
        expected = {item["code"] for item in catalogue}
        self.assertEqual(len(expected), 22)
        match = re.search(r"const SECTIONS = new Set\(\[(.*?)\]\);", edge, flags=re.S)
        self.assertIsNotNone(match)
        edge_codes = set(re.findall(r'"([^"]+)"', match.group(1)))
        self.assertEqual(edge_codes, expected)

    def test_all_catalogue_sections_have_worker_guidance(self):
        catalogue = json.loads((ROOT / "frontend" / "sections.json").read_text(encoding="utf-8"))
        worker = (ROOT / "world_shards" / "topic_studio_worker.py").read_text(encoding="utf-8")
        guidance_codes = set(re.findall(r'^\s*"([^"]+)":', worker, flags=re.M))
        self.assertTrue({item["code"] for item in catalogue}.issubset(guidance_codes))


if __name__ == "__main__":
    unittest.main()

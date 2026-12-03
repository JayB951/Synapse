import unittest
from unittest.mock import patch

import world_explorer_space_collector as collector


class WorldExplorerSpaceCollectorTests(unittest.TestCase):
    def test_gbif_selection_requires_species_and_reusable_photo_license(self):
        payload = {
            "results": [
                {
                    "speciesKey": 101,
                    "species": "Species alpha",
                    "key": 9001,
                    "vernacularName": "Alpha",
                    "media": [{
                        "identifier": "https://images.example/alpha.jpg",
                        "license": "http://creativecommons.org/licenses/by/4.0/",
                        "creator": "A Photographer",
                    }],
                },
                {
                    "speciesKey": 102,
                    "species": "Species beta",
                    "media": [{
                        "identifier": "https://images.example/beta.jpg",
                        "license": "http://creativecommons.org/licenses/by-nc/4.0/",
                    }],
                },
                {
                    "taxonKey": 103,
                    "scientificName": "Genus gamma",
                    "media": [{
                        "identifier": "https://images.example/gamma.jpg",
                        "license": "CC0",
                    }],
                },
            ]
        }
        with patch.object(collector, "request_json", return_value=payload):
            selected = collector.gbif_species_candidate(set())
        self.assertEqual(selected["taxon_key"], 101)
        self.assertEqual(selected["scientific_name"], "Species alpha")
        self.assertEqual(selected["image_url"], "https://images.example/alpha.jpg")


    def test_gbif_without_licensed_photos_returns_fact_only_candidate_instead_of_failing(self):
        payload = {"results": [{
            "speciesKey": 303,
            "species": "Species without reusable image",
            "key": 9303,
            "vernacularName": "Kép nélküli faj",
            "media": [{
                "identifier": "https://images.example/restricted.jpg",
                "license": "http://creativecommons.org/licenses/by-nc/4.0/",
            }],
        }]}
        with patch.object(collector, "request_json", return_value=payload):
            selected = collector.gbif_species_candidate(set())
        self.assertEqual(selected["taxon_key"], 303)
        self.assertIsNone(selected["image_url"])
        self.assertIsNone(selected["media"])

    def test_gbif_details_ignores_plain_string_vernacular_entries(self):
        candidate = {
            "taxon_key": 123,
            "scientific_name": "Species example",
            "vernacular_name": "Fallback common name",
        }
        with patch.object(collector, "request_json", side_effect=[
            {"canonicalName": "Species example"},
            ["unexpected plain string", "another malformed entry"],
            [{"description": "A useful species description."}],
            {"extract": "Wikipedia context."},
        ]):
            details = collector.gbif_species_details(candidate)
        self.assertEqual(details["common_name"], "Fallback common name")
        self.assertEqual(details["descriptions"], ["A useful species description."])
        self.assertEqual(details["wikipedia_extract"], "Wikipedia context.")

    def test_nasa_selection_ignores_previously_used_planets_and_handles_numeric_strings(self):
        planets = [
            {
                "pl_name": "Already used", "pl_rade": "1.0", "pl_bmasse": "1.0",
                "pl_eqt": "280", "pl_orbeccen": "0.0", "pl_insol": "1.0",
                "discoverymethod": "Transit",
            },
            {
                "pl_name": "New eccentric world", "pl_rade": "12.0", "pl_bmasse": "150.0",
                "pl_eqt": "1200", "pl_orbeccen": "0.7", "pl_insol": "0.1",
                "discoverymethod": "Radial Velocity",
            },
        ]
        with patch.object(collector, "request_json", return_value=planets):
            selected = collector.nasa_planet_candidate({"already used"})
        self.assertEqual(selected["pl_name"], "New eccentric world")


if __name__ == "__main__":
    unittest.main()

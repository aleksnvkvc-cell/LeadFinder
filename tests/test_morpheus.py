"""Morpheus offline tests: bounded deep scan, deduplication, scoring and CRM preservation."""
import sqlite3
import unittest
from unittest.mock import patch

from morpheus_search import build_deep_query, priority_score, scan, score_saved_row, tile_bounds
from leadfinder_global import connect, save_search


class MorpheusTests(unittest.TestCase):
    def test_tiles_are_bounded_and_count_is_fixed(self):
        tiles = tile_bounds((44.7, 20.3, 44.9, 20.6))
        self.assertEqual(len(tiles), 4)
        self.assertLess(tiles[0][0], 44.7)
        for south, west, north, east in tiles:
            self.assertLess(south, north)
            self.assertLess(west, east)

    def test_dentist_checks_both_osm_tags(self):
        query = build_deep_query("stomatolog", (44.7, 20.3, 44.9, 20.6))
        self.assertIn('["amenity"="dentist"]', query)
        self.assertIn('["healthcare"="dentist"]', query)
        self.assertIn("out center 1000", query)

    def test_deep_deduplicates_overlapping_tiles(self):
        a = {"type": "node", "id": 7, "tags": {"name": "Dental One", "email": "team@example.org"}}
        b = {"type": "way", "id": 8, "tags": {"name": "Dental Two", "website": "https://example.org"}}
        with patch("morpheus_search.osm.geocode_city", return_value=(44.7, 20.3, 44.9, 20.6)), \
             patch("morpheus_search.osm._download", side_effect=[[a], [a, b], [a], []]) as downloader, \
             patch("morpheus_search.time.sleep") as sleeper:
            rows = list(scan("RS", "Beograd", "stomatolog", mode="deep"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "node/7")
        self.assertEqual(rows[1][-1], "listed")
        self.assertEqual(downloader.call_count, 4)
        self.assertEqual(sleeper.call_count, 3)

    def test_normal_mode_keeps_existing_search_backend(self):
        row = ("node/1", "A", "RS", "Beograd", "dentist", "", "", "", "",
               "https://www.openstreetmap.org/node/1", "sr", "not_listed_in_osm")
        with patch("morpheus_search.osm.scan", return_value=iter([row])):
            self.assertEqual(list(scan("RS", "Beograd", "dentist")), [row])

    def test_priority_score_is_explainable(self):
        row = ("node/1", "A", "RS", "Beograd", "dentist", "Test 3", "123",
               "info@example.org", "", "https://www.openstreetmap.org/node/1", "sr", "not_listed_in_osm")
        score, reasons = priority_score(row)
        self.assertEqual(score, 100)
        self.assertIn("Email", reasons)
        saved = ("node/1", "A", "RS", "Beograd", "dentist", "info@example.org",
                 "not_listed_in_osm", "unverified", 1, "", "123", "", "")
        self.assertEqual(score_saved_row(saved)[0], 0)

    def test_deep_scan_preserves_followup_permission(self):
        db = connect(":memory:")
        row = ("node/1", "A", "RS", "Beograd", "dentist", "", "",
               "info@example.org", "", "https://www.openstreetmap.org/node/1", "sr",
               "not_listed_in_osm")
        with db:
            db.execute("INSERT INTO global_leads (osm_id,name,country,city,category,address,phone,email,website,osm_url,language,website_status,updated_at,contact_permission) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (*row, "now", "verified"))
        self.assertEqual(save_search(db, "RS", "Beograd", "dentist", scanner=lambda *args: iter([row])), 1)
        self.assertEqual(db.execute("SELECT contact_permission FROM global_leads").fetchone()[0], "verified")
        db.close()


if __name__ == "__main__":
    unittest.main()

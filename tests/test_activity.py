"""Offline lifecycle tests; OSM status is not independent proof of operations."""
import unittest
from datetime import date
from unittest.mock import patch

from business_activity import activity_assessment, potentially_operating
import global_search
import morpheus_search


class ActivityFilterTests(unittest.TestCase):
    def test_closed_lifecycle_tags_are_excluded(self):
        for tags in (
            {"disused:shop": "hairdresser", "name": "Old barbershop"},
            {"abandoned:amenity": "restaurant", "name": "Old restaurant"},
            {"was:amenity": "dentist", "name": "Old dentist"},
            {"demolished:building": "yes", "amenity": "dentist"},
            {"status": "closed", "amenity": "dentist"},
            {"operational_status": "inactive"},
            {"shop": "vacant"},
            {"closed": "yes"},
            {"opening_hours": "closed"},
            {"end_date": "2020-01-01"},
            {"opening_date": "2099-01-01"},
            {"construction:shop": "supermarket"},
        ):
            with self.subTest(tags=tags):
                ok, reason = activity_assessment(tags, today=date(2026, 12, 22))
                self.assertFalse(ok)
                self.assertTrue(reason)

    def test_missing_status_is_unknown_not_confirmed_active(self):
        ok, note = activity_assessment({"amenity": "dentist", "name": "Example"})
        self.assertTrue(ok)
        self.assertIn("nije nezavisno potvrđena", note)

    def test_daily_closed_business_is_not_misclassified(self):
        # opening_hours=Mo-Fr 09:00-17:00 does not mean permanently closed.
        self.assertTrue(potentially_operating(
            {"tags": {"shop": "hairdresser", "opening_hours": "Mo-Fr 09:00-17:00"}}
        ))

    def test_normal_scan_excludes_closed(self):
        items = [
            {"type": "node", "id": 1,
             "tags": {"name": "Operating candidate", "amenity": "dentist"}},
            {"type": "node", "id": 2,
             "tags": {"name": "Closed clinic", "amenity": "dentist", "disused": "yes"}},
        ]
        with patch.object(global_search, "geocode_city", return_value=(44.7, 20.3, 44.9, 20.6)), \
             patch.object(global_search, "_download", return_value=items):
            results = list(global_search.scan("RS", "Beograd", "dentist"))
        self.assertEqual([row[0] for row in results], ["node/1"])

    def test_deep_scan_excludes_closed(self):
        items = [
            {"type": "node", "id": 5,
             "tags": {"name": "Closed clinic", "healthcare": "dentist", "status": "closed"}},
            {"type": "way", "id": 8,
             "tags": {"name": "Open candidate", "amenity": "dentist"}},
        ]
        with patch.object(global_search, "geocode_city", return_value=(44.7, 20.3, 44.9, 20.6)), \
             patch.object(global_search, "_download", return_value=items), \
             patch("morpheus_search.time.sleep"):
            rows = list(morpheus_search.scan("RS", "Beograd", "stomatolog", mode="deep"))
        self.assertEqual([row[0] for row in rows], ["way/8"])


if __name__ == "__main__":
    unittest.main()

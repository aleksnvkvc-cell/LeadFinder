import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from global_search import build_query, valid_country, scan as global_scan
from leadfinder_global import connect, list_leads, make_draft, approve, parse_cities, save_search, write_leads_csv


class GlobalLeadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = connect(str(Path(self.temp.name) / "data.sqlite3"))
        self.row = ("node/1", "Example Dentist", "GB", "London", "dentist", "",
                    "", "hello@example.org", "", "https://www.openstreetmap.org/node/1",
                    "en", "not_listed_in_osm")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_validates_country_and_category(self):
        self.assertEqual(valid_country(" gb "), "GB")
        with self.assertRaises(ValueError):
            valid_country('GB";out;')
        with self.assertRaises(ValueError):
            build_query("GB", "London", "invalid", (51.3, -0.5, 51.7, 0.3))

    def test_drafts_need_verified_permission_for_approval(self):
        with patch("leadfinder_global.scan", return_value=iter([self.row])):
            self.assertEqual(save_search(self.db, "GB", "London", "dentist"), 1)
        make_draft(self.db, "node/1", "Web Studio")
        with self.assertRaises(ValueError):
            approve(self.db, "node/1")
        with self.db:
            self.db.execute("UPDATE global_leads SET contact_permission='verified' WHERE osm_id='node/1'")
        approve(self.db, "node/1")
        self.assertEqual(self.db.execute("SELECT status FROM outreach_drafts").fetchone()[0], "approved")

    def test_opt_out_prevents_draft(self):
        with patch("leadfinder_global.scan", return_value=iter([self.row])):
            save_search(self.db, "GB", "London", "dentist")
        with self.db:
            self.db.execute("UPDATE global_leads SET do_not_contact=1 WHERE osm_id='node/1'")
        with self.assertRaises(ValueError):
            make_draft(self.db, "node/1", "Web Studio")

    def test_scan_preserves_permission_after_refresh(self):
        with patch("leadfinder_global.scan", return_value=iter([self.row])):
            save_search(self.db, "GB", "London", "dentist")
            with self.db:
                self.db.execute("UPDATE global_leads SET contact_permission='verified' WHERE osm_id='node/1'")
            save_search(self.db, "GB", "London", "dentist")
        result = self.db.execute("SELECT contact_permission FROM global_leads").fetchone()
        self.assertEqual(result[0], "verified")


    def test_prospects_prioritize_contacts_and_respect_scope(self):
        def lead(osm_id, name, city, phone="", website=""):
            return (osm_id, name, "GB", city, "dentist", "", phone, "", website,
                    "", "en", "listed" if website else "not_listed_in_osm")

        records = [
            lead("node/2", "A No contact", "London"),
            lead("node/3", "B Phone", "London", phone="020 5555 0100"),
            lead("node/4", "C Website", "London", website="https://example.org"),
            lead("node/5", "D Other city", "York"),
            lead("node/6", "E Blocked", "London", phone="020 5555 0101"),
        ]
        with patch("leadfinder_global.scan", return_value=iter(records)):
            save_search(self.db, "GB", "London", "dentist")
        with self.db:
            self.db.execute("UPDATE global_leads SET do_not_contact = 1 WHERE osm_id = 'node/6'")
        scope = ("GB", ("london",), "dentist")
        prospects = list_leads(self.db, search=scope, prospects_only=True)
        self.assertEqual([row[0] for row in prospects], ["node/3", "node/2"])
        self.assertEqual(prospects[0][10], "020 5555 0100")
        all_results = list_leads(self.db, search=scope)
        self.assertEqual([row[0] for row in all_results], ["node/3", "node/2", "node/4", "node/6"])
        multi_scope = ("GB", ("London", "York"), "dentist")
        multi = list_leads(self.db, search=multi_scope, prospects_only=True)
        self.assertEqual([row[0] for row in multi], ["node/3", "node/2", "node/5"])
        contacts = list_leads(self.db, search=multi_scope, prospects_only=True, contacts_only=True)
        self.assertEqual([row[0] for row in contacts], ["node/3"])
        output = io.StringIO()
        write_leads_csv(output, contacts)
        output.seek(0)
        exported = list(csv.DictReader(output))
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["Firma"], "B Phone")
        self.assertEqual(exported[0]["Telefon"], "020 5555 0100")

    def test_parse_cities_validates_and_deduplicates_names(self):
        self.assertEqual(parse_cities(" Beograd, Novi Sad, beograd, ", "stomatolog"),
                         ("Beograd", "Novi Sad"))
        for invalid in (" , ", ",".join(str(i) for i in range(11)), "a" * 121):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_cities(invalid, "stomatolog")


    def test_query_uses_bbox(self):
        query = build_query("GB", "London", "dentist", (51.3, -0.5, 51.7, 0.3))
        self.assertIn('["amenity"="dentist"]["name"](51.300000,-0.500000,51.700000,0.300000)', query)
        self.assertNotIn("map_to_area", query)

    def test_city_geocoder_cache(self):
        import json
        from unittest.mock import MagicMock
        import global_search
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps([{
            "boundingbox": ["51.3", "51.7", "-0.5", "0.3"],
            "addresstype": "city",
        }]).encode("utf-8")
        with patch.object(global_search, "CACHE_FILE", Path(self.temp.name) / "geocache.json"):
            with patch.object(global_search, "urlopen", return_value=response) as request:
                self.assertEqual(global_search.geocode_city("GB", "Edinburgh"), (51.3, -0.5, 51.7, 0.3))
                self.assertEqual(global_search.geocode_city("GB", "Edinburgh"), (51.3, -0.5, 51.7, 0.3))
                self.assertEqual(request.call_count, 1)

    def test_global_scan_includes_businesses_with_and_without_sites(self):
        elements = [
            {"type": "node", "id": 1, "tags": {"name": "Practice A"}},
            {"type": "way", "id": 2, "tags": {"name": "Practice B", "website": "https://example.com"}},
        ]
        with patch("global_search.geocode_city", return_value=(51.3, -0.5, 51.7, 0.3)):
            with patch("global_search._download", return_value=elements):
                rows = list(global_scan("GB", "London", "dentist"))
        self.assertEqual([row[-1] for row in rows], ["not_listed_in_osm", "listed"])

    def test_serbian_legacy_search_uses_shared_engine(self):
        from leadfinder import scan as local_scan
        example = ("node/1", "Salon A", "RS", "Beograd", "hairdresser", "",
                   "", "", "", "https://www.openstreetmap.org/node/1", "sr",
                   "not_listed_in_osm")
        with patch("global_search.scan", return_value=iter([example])):
            results = list(local_scan("Beograd", "frizer"))
        self.assertEqual(results[0][1][1], "Salon A")


    def test_overpass_fallback_on_timeout(self):
        import json
        from io import BytesIO
        import global_search
        from urllib.error import URLError
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size=-1):
                return json.dumps({"elements": [{"type": "node", "id": 1}]}).encode()
        with patch.dict("os.environ", {"LEADFINDER_OVERPASS_URL": ""}):
            with patch.object(global_search, "urlopen", side_effect=[URLError("timeout"), Response()]) as remote:
                self.assertEqual(len(global_search._download("[out:json];node(1);out;")), 1)
                self.assertEqual(remote.call_count, 2)

    def test_http_429_does_not_rotate_hosts(self):
        import global_search
        from urllib.error import HTTPError
        error = HTTPError("https://example.org", 429, "Too Many Requests", {}, None)
        with patch.dict("os.environ", {"LEADFINDER_OVERPASS_URL": ""}):
            with patch.object(global_search, "urlopen", side_effect=error) as remote:
                with self.assertRaises(global_search.SearchError) as failure:
                    global_search._download("[out:json];node(1);out;")
                self.assertIn("HTTP 429", str(failure.exception))
                self.assertEqual(remote.call_count, 1)


if __name__ == "__main__":
    unittest.main()

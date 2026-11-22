import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from global_search import build_query, valid_country
from leadfinder_global import connect, make_draft, approve, save_search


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
            build_query("GB", "London", "invalid")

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


if __name__ == "__main__":
    unittest.main()

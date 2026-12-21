"""Offline autopilot tests: opt-in records, eligibility, repeated recipients."""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from leadfinder_global import connect
from morpheus_autopilot import (
    check_candidate_health, import_optin_csv, validate_optin_record,
)
from morpheus_mailer import ensure_delivery_table, next_eligible_preview


class AutopilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "consent.csv"
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        ensure_delivery_table(self.db)

    def lead(self, oid, email="test@example.org", blocked=0):
        with self.db:
            self.db.execute("""
              INSERT INTO global_leads(
                osm_id,name,country,city,category,address,phone,email,
                website,osm_url,language,website_status,updated_at,do_not_contact)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                oid, "Test Business", "RS", "Beograd", "stomatolog", "", "",
                email, "", "https://www.openstreetmap.org/" + oid, "sr",
                "not_listed_in_osm", "2026-01-01T00:00:00", blocked,
            ))

    def csvfile(self, rows):
        with self.path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=["email", "consent_source", "consent_at"])
            writer.writeheader()
            writer.writerows(rows)
        return self.path

    def record(self, email="test@example.org"):
        return {
            "email": email,
            "consent_source": "Email subscription form receipt #0001",
            "consent_at": "2025-01-01T10:00:00+00:00",
        }

    def test_import_matching_optin_autoprepares_approved(self):
        self.lead("node/1")
        path = self.csvfile([self.record()])
        result = import_optin_csv(self.db, path, "Sample Studio")
        self.assertEqual(result, {"imported": 1, "prepared": 1, "unmatched": 0})
        self.assertEqual(
            self.db.execute("SELECT status FROM outreach_drafts").fetchone()[0], "approved"
        )
        self.assertEqual(
            self.db.execute("SELECT contact_permission FROM global_leads").fetchone()[0], "verified"
        )
        self.assertEqual(next_eligible_preview(self.db)[0]["recipient"], "test@example.org")
        self.assertEqual(check_candidate_health(self.db)["ready"], 1)

    def test_nonmatching_email_never_prepared(self):
        self.lead("node/1")
        result = import_optin_csv(self.db, self.csvfile([self.record("else@example.org")]), "Studio")
        self.assertEqual(result["prepared"], 0)
        self.assertFalse(self.db.execute("SELECT * FROM outreach_drafts").fetchall())

    def test_blocked_contact_never_prepared(self):
        self.lead("node/1", blocked=1)
        report = import_optin_csv(self.db, self.csvfile([self.record()]), "Studio")
        self.assertEqual(report["prepared"], 0)
        self.assertEqual(check_candidate_health(self.db)["opt_out"], 1)

    def test_ambiguous_duplicate_osm_leads_are_skipped(self):
        self.lead("node/1")
        self.lead("node/2")
        result = import_optin_csv(self.db, self.csvfile([self.record()]), "Studio")
        self.assertEqual(result["prepared"], 0)

    def test_missing_consent_documentation_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_optin_record({"email": "test@example.org", "consent_source": "", "consent_at": "2025-01-01T10:00:00Z"})

    def test_future_consent_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_optin_record({"email": "test@example.org", "consent_source": "Signed mailing signup", "consent_at": "2099-01-01T10:00:00Z"})

    def test_duplicate_recipient_suppressed_across_lead_ids(self):
        self.lead("node/1")
        self.lead("node/2")
        with self.db:
            for oid in ("node/1", "node/2"):
                self.db.execute(
                    "UPDATE global_leads SET contact_permission='verified' WHERE osm_id=?", (oid,)
                )
                self.db.execute(
                    "INSERT INTO outreach_drafts(osm_id,subject,body,status,updated_at) VALUES (?,?,?,'approved',?)",
                    (oid, "Subject", "Body", "2026-01-01T00:00:00")
                )
            self.db.execute(
                "INSERT INTO outreach_delivery(osm_id,recipient,subject,state,attempted_at) VALUES (?,?,?,'sent',?)",
                ("node/1", "test@example.org", "Subject", "2026-01-01T00:00:00+00:00")
            )
        candidate, _ = next_eligible_preview(self.db)
        self.assertIsNone(candidate)


if __name__ == "__main__":
    unittest.main()

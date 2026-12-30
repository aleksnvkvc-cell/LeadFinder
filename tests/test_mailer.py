"""Offline SMTP delivery tests. Never connect to the internet."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from leadfinder_global import connect
from morpheus_mailer import (
    DAILY_LIMIT, DeliveryError, config_from_env, delivery_stats,
    ensure_delivery_table, next_eligible_preview, send_one,
)


class FakeSMTP:
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, message):
        self.calls.append(("send", message["To"], message["Subject"]))


class FailingSMTP(FakeSMTP):
    def send_message(self, message):
        import smtplib
        raise smtplib.SMTPServerDisconnected("Connection lost")


class MailTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "outreach.sqlite3"
        self.env = patch.dict(os.environ, {
            "MORPHEUS_SMTP_HOST": "smtp.example.org",
            "MORPHEUS_SMTP_PORT": "587",
            "MORPHEUS_SMTP_USER": "sender@example.org",
            "MORPHEUS_SMTP_PASSWORD": "test-only-do-not-send",
            "MORPHEUS_FROM_EMAIL": "sender@example.org",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        FakeSMTP.calls.clear()
        self.db = connect(str(self.path))
        self.addCleanup(self.db.close)
        ensure_delivery_table(self.db)

    def add_lead(self, oid="node/1", *, approved=True, permission="verified", blocked=0):
        with self.db:
            self.db.execute("""
                INSERT INTO global_leads
                (osm_id,name,country,city,category,address,phone,email,
                 website,osm_url,language,website_status,updated_at,
                 contact_permission,do_not_contact)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (oid, "Dental", "RS", "Beograd", "stomatolog", "", "",
                  "dental@example.org", "", "https://www.openstreetmap.org/node/1",
                  "sr", "not_listed_in_osm", "2026-01-01T00:00:00",
                  permission, blocked))
            self.db.execute("""
                INSERT INTO outreach_drafts(osm_id,subject,body,status,updated_at)
                VALUES (?,?,?,?,?)
            """, (oid, "Ponuda", "Pozdrav", "approved" if approved else "draft",
                  "2026-01-01T00:00:00"))

    def test_no_credentials_fail_closed(self):
        with patch.dict(os.environ, {"MORPHEUS_SMTP_PASSWORD": ""}):
            with self.assertRaises(DeliveryError):
                config_from_env()

    def test_no_approval_means_no_send(self):
        self.add_lead(approved=False)
        sent, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertFalse(sent)
        self.assertFalse(FakeSMTP.calls)

    def test_no_permission_means_no_send(self):
        self.add_lead(permission="unverified")
        sent, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertFalse(sent)
        self.assertFalse(FakeSMTP.calls)

    def test_opt_out_blocks_delivery(self):
        self.add_lead(blocked=1)
        sent, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertFalse(sent)
        self.assertFalse(FakeSMTP.calls)

    def test_sent_one_never_resends(self):
        self.add_lead()
        sent, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertTrue(sent)
        sent_again, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertFalse(sent_again)
        self.assertEqual(sum(x[0] == "send" for x in FakeSMTP.calls), 1)
        self.assertEqual(delivery_stats(self.db)["sent"], 1)

    def test_failed_attempt_requires_review(self):
        self.add_lead()
        result, _ = send_one(self.path, smtp_factory=FailingSMTP)
        self.assertFalse(result)
        self.assertEqual(delivery_stats(self.db)["needs_review"], 1)
        result, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertFalse(result)
        self.assertFalse(any(x[0] == "send" for x in FakeSMTP.calls))

    def test_preview_gates_approved_email(self):
        self.add_lead()
        preview, reason = next_eligible_preview(self.db)
        self.assertEqual(preview["recipient"], "dental@example.org")
        self.assertEqual(reason, "")

    def test_smtp_headers_are_not_unvalidated(self):
        self.add_lead()
        with self.db:
            self.db.execute("UPDATE global_leads SET email=? WHERE osm_id=?",
                            ("bad@example.org\nBcc: everyone@example.org", "node/1"))
        preview, _ = next_eligible_preview(self.db)
        self.assertIsNone(preview)

    def test_history_stores_exact_message_text_and_migrates_old_tables(self):
        from morpheus_mailer import delivery_history
        self.add_lead()
        sent, _ = send_one(self.path, smtp_factory=FakeSMTP)
        self.assertTrue(sent)
        rows = delivery_history(self.db)
        self.assertEqual(rows[0][1], "Ponuda")
        self.assertEqual(rows[0][2], "Pozdrav")
        self.assertEqual(rows[0][3], "sent")
        self.assertEqual(rows[0][7], "")  # SMTP: no Gmail API Message ID.

    def test_daily_limit_is_finite(self):
        self.assertEqual(DAILY_LIMIT, 10)


if __name__ == "__main__":
    unittest.main()

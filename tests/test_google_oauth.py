"""OAuth2 transport security tests; no Google authorization or network calls."""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import morpheus_google_oauth as oauth
from morpheus_mailer import check_transport_config, send_one
from leadfinder_global import connect
from morpheus_mailer import ensure_delivery_table


CLIENT = {"installed": {
    "client_id": "test-client.apps.googleusercontent.com",
    "client_secret": "test-client-public-secret",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
    "token_uri": "https://oauth2.googleapis.com/token",
}}


def fake_dpapi(data, *, decrypt=False):
    return base64.b64decode(data) if decrypt else base64.b64encode(data)


class OAuthSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "oauth.json"
        self.db_path = Path(self.tmp.name) / "leads.sqlite3"
        p = patch.object(oauth, "OAUTH_STORE", self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_encrypted_oauth_refresh_token_roundtrip(self):
        with patch.object(oauth, "_protect", side_effect=fake_dpapi):
            creds = json.dumps({"refresh_token": "sensitive-refresh-token",
                                "token": "sensitive-access-token"})
            oauth._write_vault(CLIENT, creds, "neodesignserbia@gmail.com")
            self.assertTrue(oauth.has_connection())
            disk = self.path.read_text(encoding="utf-8")
            self.assertNotIn("sensitive-refresh-token", disk)
            self.assertNotIn("sensitive-access-token", disk)
            client, loaded, sender = oauth._read_vault()
            self.assertEqual(client, CLIENT)
            self.assertEqual(sender, "neodesignserbia@gmail.com")
            self.assertEqual(loaded["refresh_token"], "sensitive-refresh-token")
            oauth.disconnect_google()
            self.assertFalse(oauth.has_connection())

    def test_invalid_oauth_client_refused(self):
        invalid = dict(CLIENT)
        invalid["installed"] = dict(CLIENT["installed"],
                                     token_uri="https://attacker.example/token")
        with self.assertRaises(oauth.GoogleOAuthError):
            oauth._validate_client(invalid)

    def test_corrupt_vault_never_falls_back_to_smtp(self):
        self.path.write_text("corrupt token!", encoding="utf-8")
        with self.assertRaises(oauth.GoogleOAuthError):
            check_transport_config()

    def test_oauth_delivery_does_not_touch_smtp(self):
        db = connect(str(self.db_path))
        try:
            ensure_delivery_table(db)
            with db:
                db.execute("""
                    INSERT INTO global_leads
                    (osm_id,name,country,city,category,address,phone,email,
                     website,osm_url,language,website_status,updated_at,
                     contact_permission,do_not_contact)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, ("node/991", "Test lead", "RS", "Beograd", "stomatolog",
                      "", "", "testing@example.org", "",
                      "https://www.openstreetmap.org/node/991",
                      "sr", "not_listed_in_osm", "2026-01-01T00:00:00",
                      "verified", 0))
                db.execute("""
                    INSERT INTO outreach_drafts(osm_id,subject,body,status,updated_at)
                    VALUES (?,?,?,?,?)
                """, ("node/991", "Test", "Hello", "approved",
                      "2026-01-01T00:00:00"))
        finally:
            db.close()
        self.path.write_text("test connection", encoding="utf-8")
        with patch.object(oauth, "configured_google_sender",
                          return_value="neodesignserbia@gmail.com"), \
             patch.object(oauth, "send_via_gmail", return_value="gmail-message-id") as gmail, \
             patch("morpheus_mailer.config_from_env") as smtp_config:
            sent, note = send_one(self.db_path)
            self.assertTrue(sent)
            self.assertIn("Gmail API", note)
            gmail.assert_called_once()
            self.assertEqual(gmail.call_args.args[0]["From"],
                             "neodesignserbia@gmail.com")
            smtp_config.assert_not_called()
        db = connect(str(self.db_path))
        try:
            from morpheus_mailer import delivery_history
            entries = delivery_history(db)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0][2], "Hello")
            self.assertEqual(entries[0][3], "sent")
            self.assertEqual(entries[0][7], "gmail-message-id")
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()

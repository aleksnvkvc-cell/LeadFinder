"""Offline security regression tests: no network and no real credentials."""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import morpheus_secure_settings as vault
from morpheus_mailer import DeliveryError, config_from_env, validate_smtp_config


class SecureSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "smtp.json"
        self.path_patch = patch.object(vault, "CONFIG_FILE", self.file)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)

    @staticmethod
    def fake_dpapi(value, *, decrypt=False):
        # Test stub only: production uses Windows user-profile DPAPI.
        return base64.b64decode(value) if decrypt else base64.b64encode(value)

    def test_secret_not_stored_plaintext_and_roundtrips(self):
        with patch.object(vault, "_protect", side_effect=self.fake_dpapi):
            vault.save_settings("smtp.gmail.com", 587, "sender@example.com",
                                "secret-test-pass", "sender@example.com")
            raw = self.file.read_text("utf-8")
            self.assertNotIn("secret-test-pass", raw)
            self.assertEqual(vault.load_settings(), (
                "smtp.gmail.com", 587, "sender@example.com",
                "secret-test-pass", "sender@example.com"
            ))
            vault.delete_settings()
            self.assertFalse(self.file.exists())

    @unittest.skipUnless(sys.platform == "win32", "DPAPI requires Windows")
    def test_real_windows_dpapi_roundtrip(self):
        vault.save_settings("smtp.gmail.com", 587, "sender@example.com",
                            "windows-test-only-secret", "sender@example.com")
        self.assertNotIn("windows-test-only-secret", self.file.read_text("utf-8"))
        self.assertEqual(vault.load_settings()[3], "windows-test-only-secret")

    def test_bad_ciphertext_fails_closed(self):
        self.file.write_text(json.dumps({
            "schema": 1, "host": "smtp.gmail.com", "port": 587,
            "user": "sender@example.com", "sender": "sender@example.com",
            "encrypted_password": "not-base64!"
        }), encoding="utf-8")
        with self.assertRaises(vault.SecureSettingsError):
            vault.load_settings()

    def test_env_absent_uses_secure_settings(self):
        keys = {"MORPHEUS_SMTP_HOST", "MORPHEUS_SMTP_PORT",
                "MORPHEUS_SMTP_USER", "MORPHEUS_SMTP_PASSWORD",
                "MORPHEUS_FROM_EMAIL"}
        env = {key: value for key, value in os.environ.items() if key not in keys}
        with patch.dict(os.environ, env, clear=True):
            with patch.object(vault, "load_settings", return_value=(
                "smtp.gmail.com", 587, "sender@example.com",
                "secret", "sender@example.com"
            )):
                result = config_from_env()
        self.assertEqual(result[1], 587)

    def test_partial_env_must_not_fall_back(self):
        with patch.dict(os.environ, {"MORPHEUS_SMTP_HOST": "smtp.gmail.com"}, clear=True):
            with patch.object(vault, "load_settings") as loader:
                with self.assertRaises(DeliveryError):
                    config_from_env()
                loader.assert_not_called()

    def test_no_unsafe_port_or_header_injection(self):
        for port in (25, 2525, 0, 99999):
            with self.assertRaises(DeliveryError):
                validate_smtp_config("smtp.gmail.com", port,
                                     "sender@example.com", "secret", "sender@example.com")
        with self.assertRaises(DeliveryError):
            validate_smtp_config("smtp.gmail.com\nBcc:x", 587,
                                 "sender@example.com", "secret", "sender@example.com")


if __name__ == "__main__":
    unittest.main()

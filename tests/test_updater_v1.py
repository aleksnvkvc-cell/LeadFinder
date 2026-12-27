"""Offline tests for the first Morpheus one-button update download."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

import updater_v1


def archive_bytes(filename="Morpheus.exe", body=b"MZ" + b"\0" * 128):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(filename, body)
    return buffer.getvalue()


class Response:
    def __init__(self, data):
        self.reader = io.BytesIO(data)

    def read(self, n=-1):
        return self.reader.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class UpdaterTests(unittest.TestCase):
    def test_no_token_is_non_downloadable(self):
        status, url, _ = updater_v1.check_for_updates(token="")
        self.assertEqual(status, "authentication_needed")
        self.assertTrue(url.startswith("https://github.com/"))

    def test_compare_prevents_old_or_divergent_versions(self):
        old_sha, new_sha = "a" * 40, "b" * 40
        with patch.object(updater_v1, "_json", return_value={"status": "behind"}):
            self.assertFalse(updater_v1._newer_than_current("token", old_sha, new_sha))
        with patch.object(updater_v1, "_json", return_value={"status": "ahead"}):
            self.assertTrue(updater_v1._newer_than_current("token", old_sha, new_sha))

    def test_verified_download_stages_expected_exe(self):
        data = archive_bytes()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(updater_v1, "_latest", return_value=("b" * 40, 5)), \
             patch.object(updater_v1, "_newer_than_current", return_value=True), \
             patch.object(updater_v1, "_artifact", return_value=(9, hashlib.sha256(data).hexdigest())):
            target = updater_v1.download_update(
                token="test", destination=tmp, opener=lambda req, timeout=60: Response(data)
            )
            self.assertEqual(Path(target).read_bytes(), b"MZ" + b"\0" * 128)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_digest_mismatch_aborts_and_cleans_up(self):
        data = archive_bytes()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(updater_v1, "_latest", return_value=("b" * 40, 5)), \
             patch.object(updater_v1, "_newer_than_current", return_value=True), \
             patch.object(updater_v1, "_artifact", return_value=(9, "0" * 64)):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                updater_v1.download_update(
                    token="test", destination=tmp,
                    opener=lambda req, timeout=60: Response(data)
                )
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_reject_zip_with_unexpected_member(self):
        data = archive_bytes("../evil.exe")
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(updater_v1, "_latest", return_value=("b" * 40, 5)), \
             patch.object(updater_v1, "_newer_than_current", return_value=True), \
             patch.object(updater_v1, "_artifact", return_value=(9, hashlib.sha256(data).hexdigest())):
            with self.assertRaisesRegex(ValueError, "Morpheus.exe"):
                updater_v1.download_update(
                    token="test", destination=tmp,
                    opener=lambda req, timeout=60: Response(data)
                )
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_redirect_strips_token(self):
        req = Request(
            "https://api.github.com/repos/example/actions/artifacts/123/zip",
            headers={"Authorization": "Bearer SECRET", "Accept": "application/zip"}
        )
        handler = updater_v1.ArtifactRedirect()
        dest = handler.redirect_request(
            req, None, 302, "", {},
            "https://objects.githubusercontent.com/signed-download"
        )
        self.assertIsNotNone(dest)
        self.assertNotIn("Authorization", dest.headers)
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "", {}, "http://unknown.invalid/bad")


if __name__ == "__main__":
    unittest.main()

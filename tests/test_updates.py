"""Offline tests for update checks and dentist search category."""
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import updates
from global_search import CATEGORIES as GLOBAL_CATEGORIES, build_query
from leadfinder import CATEGORIES as LOCAL_CATEGORIES


class FakeResponse:
    def __init__(self, data):
        self.data = json.dumps(data).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, *_):
        return self.data


class UpdatesTests(unittest.TestCase):
    def test_private_repo_without_token_does_not_call_network(self):
        def forbidden(*args, **kwargs):
            self.fail("Never call GitHub without authorization")
        result = updates.check_for_updates(token="", opener=forbidden)
        self.assertEqual(result[0], "authentication_needed")
        self.assertIn("github.com", result[1])

    def test_current_version_is_up_to_date(self):
        sha = "a" * 40
        payload = {"workflow_runs": [{
            "head_sha": sha, "html_url":
            "https://github.com/aleksnvkvc-cell/LeadFinder/actions/runs/123"
        }]}
        result = updates.check_for_updates(
            token="test", current_sha=sha,
            opener=lambda *args, **kwargs: FakeResponse(payload),
        )
        self.assertEqual(result[0], "up_to_date")

    def test_different_version_reports_update(self):
        payload = {"workflow_runs": [{
            "head_sha": "b" * 40,
            "html_url": "https://github.com/aleksnvkvc-cell/LeadFinder/actions/runs/123"
        }]}
        result = updates.check_for_updates(
            token="test", current_sha="a" * 40,
            opener=lambda *args, **kwargs: FakeResponse(payload),
        )
        self.assertEqual(result[0], "update_available")

    def test_malformed_github_payload_reports_error(self):
        for payload in ([], {"workflow_runs": {}}, {"workflow_runs": [None]},
                        {"workflow_runs": [{"head_sha": None}]}):
            with self.subTest(payload=payload):
                result = updates.check_for_updates(
                    token="test", current_sha="a" * 40,
                    opener=lambda *args, **kwargs: FakeResponse(payload),
                )
                self.assertEqual(result[0], "error")

    def test_unauthorized_token(self):
        def unauthorized(*args, **kwargs):
            raise HTTPError(updates.API_URL, 401, "Unauthorized", {}, None)
        result = updates.check_for_updates(token="invalid", opener=unauthorized)
        self.assertEqual(result[0], "authentication_needed")

    def test_stomatolog_targets_osm_dentist(self):
        self.assertEqual(LOCAL_CATEGORIES["stomatolog"], ("amenity", "dentist"))
        self.assertEqual(GLOBAL_CATEGORIES["stomatolog"], ("amenity", "dentist"))
        query = build_query("RS", "Beograd", "stomatolog", (44.66, 20.25, 44.94, 20.65))
        self.assertIn('["amenity"="dentist"]', query)


if __name__ == "__main__":
    unittest.main()

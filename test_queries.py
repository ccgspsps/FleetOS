"""Offline tests exercise model output validation without credentials or network requests."""

import json
import os
from unittest import TestCase, main
from unittest.mock import patch
import httpx
from fastapi import HTTPException
import intelligence as ai


class TestQuery(TestCase):
    def test_supported(self):
        tool, _ = ai.parse("Show up to 100 vehicles above 60 mph with AC on")
        self.assertEqual((tool.above, tool.limit, tool.ac), (60, 100, True))
        self.assertEqual(ai.parse("Which vehicles are driving?")[0].status, "Driving")
        self.assertEqual(ai.parse("Why was EV-0002 flagged?")[0].vehicle, "EV-0002")

    @patch.dict(os.environ, {"OPENAI_API_KEY": "mock"})
    @patch("intelligence.httpx.post")
    def test_schema(self, post):
        def reply(payload):
            post.return_value.raise_for_status.return_value.json.return_value = {
                "choices": [{"message": {"content": json.dumps(payload)}}]
            }
            return ai.parse("Find five stationary parked cars")

        self.assertEqual(
            reply(dict(action="search", status="Parked", limit=5))[0].limit, 5
        )
        self.assertEqual(post.call_args.kwargs["timeout"], 6)
        for bad in (
            dict(action="erase"),
            dict(action="search", limit=500),
            dict(action="search", sql="anything"),
        ):
            with self.assertRaises(HTTPException) as caught:
                reply(bad)
            self.assertEqual(caught.exception.status_code, 503)
        post.side_effect = httpx.ReadTimeout("timeout")
        with self.assertRaises(HTTPException) as caught:
            reply({})
        self.assertEqual(caught.exception.status_code, 503)

    @patch.dict(os.environ, {"OPENAI_API_KEY": ""})
    def test_unsupported(self):
        for q in (
            "delete all alerts",
            "tell me a joke",
            "101 vehicles above 60 mph with AC on",
        ):
            with self.assertRaises(HTTPException) as caught:
                ai.parse(q)
            self.assertEqual(caught.exception.status_code, 422)


if __name__ == "__main__":
    main()

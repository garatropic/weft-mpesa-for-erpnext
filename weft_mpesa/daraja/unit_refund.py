import json
import unittest

import httpx

from .refund import Credentials, Payout, send


class TestPayout(unittest.TestCase):
    def test_ack_is_not_completion(self):
        key = "a" * 32
        route = Payout(
            Credentials("sandbox", "123456", "key", "secret"),
            "tester",
            "opaque",
            "https://example.org/result",
            "https://example.org/timeout",
        )
        attempts = []

        def handler(req):
            if req.method == "GET":
                return httpx.Response(200, json={"access_token": "fake", "expires_in": "3600"})
            data = json.loads(req.content)
            self.assertEqual(data["CommandID"], "BusinessPayment")
            attempts.append(data["OriginatorConversationID"])
            if len(attempts) == 2:
                raise httpx.ReadTimeout("synthetic")
            return httpx.Response(
                200,
                json={
                    "ResponseCode": "0",
                    "OriginatorConversationID": key,
                    "ConversationID": "test",
                },
            )

        for expected in ("Accepted", "Unknown"):
            self.assertEqual(
                send(route, key, "254700000000", 100, transport=httpx.MockTransport(handler)),
                expected,
            )
        self.assertEqual(attempts, [key, key])

import json
import unittest
from datetime import datetime, timedelta

import httpx

from ..policies.reconciliation import EAT, HEADER, parse_statement, window
from .client import Credentials
from .pull import fetch


class TestPull(unittest.TestCase):
    def test_pages(self):
        start = datetime(2026, 1, 1, tzinfo=EAT)
        creds = Credentials("sandbox", "123460", "test", "key")
        item = dict(
            transactionId="PAY1",
            trxDate="2026-01-01T00:00:00Z",
            transactiontype="c2b-pay-bill-debit",
            billreference="INV",
            amount=12.15,
        )

        def reply(request):
            if "oauth" in request.url.path:
                return httpx.Response(200, json=dict(access_token="token", expires_in="3600"))
            self.assertEqual(request.headers["Authorization"], "Bearer token")
            data = json.loads(request.content)
            if request.method == "POST":
                self.assertEqual(data["RequestType"], "Pull")
                return httpx.Response(200, json=dict(ShortCode="123460", ResponseStatus="1000"))
            if data["OffSetValue"] == "1":
                return httpx.Response(200, json=dict(ResponseCode="1001", Transaction="[[]]"))
            return httpx.Response(200, json=dict(ResponseCode="1000", Transaction=[[item]]))

        transport = httpx.MockTransport(reply)
        self.assertEqual(
            fetch(creds, number="0700000000", url="https://example.org/c", transport=transport), []
        )

        def pull():
            return fetch(creds, start, start + timedelta(days=1), transport=transport)

        rows = pull()
        assert rows
        self.assertEqual(str(rows[0].amount), "12.15")
        item["ShortCode"] = "999999"
        self.assertIsNone(pull())

    def test_window_and_csv(self):
        now = datetime(2026, 1, 5, 10, tzinfo=EAT)
        self.assertEqual(window(now, now - timedelta(days=3)), (now - timedelta(hours=48), True))
        self.assertEqual(
            window(now, now - timedelta(minutes=15)), (now - timedelta(minutes=30), False)
        )
        for value in ("0", "1.012", "1e2", "-12", "nan"):
            with self.assertRaises(ValueError):
                parse_statement(HEADER + f"\n123460,A,2026-01-01,Payment,{value},", "123460")

import json
import unittest
from dataclasses import replace

import httpx

from .client import Credentials
from .express import request_prompt
from .pull import _page


class TestExpress(unittest.TestCase):
    def test_accounts(self):
        base = Credentials("sandbox", "123460", "sample", "secret", "passkey")
        sent = []

        def respond(request):
            if request.method == "GET":
                return httpx.Response(200, json=dict(access_token="token", expires_in="3600"))
            body = json.loads(request.content)
            sent.append((body["BusinessShortCode"], body["PartyB"], body["TransactionType"]))
            return httpx.Response(
                200, json=dict(ResponseCode="0", CheckoutRequestID="C1", MerchantRequestID="M1")
            )

        for creds in [base, replace(base, account_type="Till", stk_shortcode="555555")]:
            result = request_prompt(
                creds,
                "0700000000",
                1,
                "INV1",
                "https://erp.example.org/stk",
                transport=httpx.MockTransport(respond),
            )
            self.assertEqual(result.status, "Pending")
        self.assertEqual(
            sent,
            [
                ("123460", "123460", "CustomerPayBillOnline"),
                ("555555", "123460", "CustomerBuyGoodsOnline"),
            ],
        )

    def test_pull_is_scoped(self):
        data = dict(
            ResponseCode="1000",
            Transaction=[
                dict(
                    transactionId="TEST1",
                    trxDate="2026-02-01T12:00:00Z",
                    transactiontype="Buy Goods",
                    amount="25",
                    billreference=None,
                )
            ],
        )
        self.assertEqual(_page(data, "123460", "Till")[0].kind, "Payment")
        self.assertEqual(_page(data, "123460", "Paybill")[0].kind, "Other")

    def test_rejection_is_distinct_from_a_missing_acknowledgment(self):
        creds = Credentials("sandbox", "123460", "sample", "secret", "passkey", "Till", "555555")

        def provider(request):
            if request.method == "GET":
                return httpx.Response(200, json=dict(access_token="token", expires_in="3600"))
            if status == 0:
                raise httpx.ReadTimeout("private")
            return httpx.Response(status, json=dict(errorCode="400.002.02", errorMessage="private"))

        for status, expected in [(400, "Rejected"), (503, "Unconfirmed"), (0, "Unconfirmed")]:
            result = request_prompt(
                creds,
                "0700000000",
                1,
                "INV1",
                "https://erp.example.org/stk",
                transport=httpx.MockTransport(provider),
            )
            self.assertEqual(result.status, expected, status)
            self.assertNotIn("private", result.diagnostic)

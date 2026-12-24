import json
import unittest
from dataclasses import replace
from decimal import Decimal

import httpx

from .client import Credentials
from .transaction_status import evaluate, parse_result, query


def sample():
    params = dict(
        ReceiptNo="TEST0001",
        CreditPartyName="123460 - Sample",
        TransactionStatus="Completed",
        Amount="100.01",
        Currency="KES",
        BillRefNumber="INV1",
    )
    return {
        "Result": dict(
            ResultType=0,
            ResultCode=0,
            ConversationID="C1",
            OriginatorConversationID="O1",
            ResultParameters=dict(
                ResultParameter=[dict(Key=k, Value=v) for k, v in params.items()]
            ),
        )
    }


class TestStatus(unittest.TestCase):
    def test_request(self):
        creds = Credentials("sandbox", "123460", "sample", "secret")
        result = "https://erp.example.org/result"
        timeout = "https://erp.example.org/timeout"
        calls: list[int] = []

        def reply(request):
            self.assertEqual(request.url.host, "sandbox.safaricom.co.ke")
            if request.method == "GET":
                return httpx.Response(200, json=dict(access_token="token", expires_in="3600"))
            self.assertEqual(request.url.path, "/mpesa/transactionstatus/v1/query")
            body = json.loads(request.content)
            self.assertEqual(body["CommandID"], "TransactionStatusQuery")
            self.assertEqual(body["Initiator"], "testuser")
            self.assertEqual(body["SecurityCredential"], "encrypted")
            self.assertEqual(body["TransactionID"], "TEST0001")
            self.assertEqual(body["PartyA"], "123460")
            self.assertEqual(body["ResultURL"], result)
            self.assertEqual(body["QueueTimeOutURL"], timeout)
            self.assertEqual(body["IdentifierType"], "2" if len(calls) == 3 else "4")
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(
                    200,
                    json=dict(ResponseCode="0", ConversationID="C1", OriginatorConversationID="O1"),
                )
            if len(calls) == 2:
                return httpx.Response(200, json=dict(ResponseCode="0"))
            raise httpx.ReadTimeout("private")

        for expected in ("Pending", "Unknown", "Unknown"):
            ack = query(
                creds,
                "testuser",
                "encrypted",
                "TEST0001",
                result,
                timeout,
                transport=httpx.MockTransport(reply),
            )
            self.assertEqual(ack.status, expected)
        query(
            replace(creds, account_type="Till", stk_shortcode="555555"),
            "testuser",
            "encrypted",
            "TEST0001",
            result,
            timeout,
            transport=httpx.MockTransport(reply),
        )
        self.assertEqual(len(calls), 4)
        self.assertEqual(
            query(
                replace(creds, environment="production"),
                "testuser",
                "encrypted",
                "TEST0001",
                result,
                timeout,
                transport=httpx.MockTransport(reply),
            ).status,
            "Unavailable",
        )
        self.assertEqual(len(calls), 4)

    def test_evidence(self):
        response = parse_result(json.dumps(sample()).encode())

        def outcome(**changes):
            return evaluate(
                replace(response, **changes), "TEST0001", "123460", Decimal("100.01"), "INV1"
            )

        self.assertEqual(outcome(), "Matched")
        self.assertEqual(outcome(code="1"), "Query failed")
        for change in (
            dict(transaction="OTHER"),
            dict(shortcode="999999"),
            dict(amount=Decimal("100.02")),
            dict(reference="INV2"),
            dict(currency="USD"),
        ):
            self.assertEqual(outcome(**change), "Conflict")
        self.assertEqual(outcome(completed=False), "Inconclusive")
        self.assertEqual(outcome(reference=None), "Needs review")
        self.assertEqual(outcome(currency=""), "Needs review")
        data = sample()
        data["Result"]["ResultParameters"]["ResultParameter"].append(dict(Key="Amount", Value=12))
        with self.assertRaises(ValueError):
            parse_result(json.dumps(data).encode())

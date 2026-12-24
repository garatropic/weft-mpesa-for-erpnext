import json
import unittest
from decimal import Decimal

from .callbacks import MAX_BODY, parse


class TestCallbacks(unittest.TestCase):
    def test_c2b_preserves_exact_amount_and_reference(self):
        raw = b'{"TransID":"TEST123","TransAmount":10.10,"BusinessShortCode":123456,"BillRefNumber":" A "}'
        claim = parse(raw, stk=False)
        assert claim
        self.assertEqual(str(claim.amount), "10.10")
        self.assertEqual(claim.reference, " A ")
        for amount in [b"0", b"false", b"-2", b"0.001", b"1e2", b"NaN", b'1,"TransAmount":2']:
            self.assertIsNone(parse(raw.replace(b"10.10", amount), stk=False))
        for body in [b"", b"[]", b"{}", b"{", raw + b" " * MAX_BODY]:
            self.assertIsNone(parse(body, stk=False))

    def test_stk_terminal_claims(self):
        callback = dict(MerchantRequestID="M1", CheckoutRequestID="C1", ResultCode=1032)

        def read():
            return parse(json.dumps({"Body": {"stkCallback": callback}}).encode(), stk=True)

        for code in (1032, 1037, 1):
            callback["ResultCode"] = code
            notice = read()
            assert notice
            self.assertEqual(notice.code, str(code))
            self.assertIsNone(notice.amount)
        items = [
            dict(Name="Amount", Value="10.25"),
            dict(Name="MpesaReceiptNumber", Value="TEST123"),
        ]
        callback["CallbackMetadata"] = {"Item": items}
        for bad in (False, 0.5, 1032, "00"):
            callback["ResultCode"] = bad
            self.assertIsNone(read())
        callback["ResultCode"] = 0
        raw = json.dumps({"Body": {"stkCallback": callback}}).encode()
        self.assertIsNone(parse(raw.replace(b'"ResultCode": 0', b'"ResultCode": -0'), stk=True))
        paid = read()
        assert paid
        self.assertEqual(
            (paid.amount, paid.transaction, paid.checkout, paid.merchant),
            (Decimal("10.25"), "TEST123", "C1", "M1"),
        )
        items.append(items[0])
        self.assertIsNone(read())

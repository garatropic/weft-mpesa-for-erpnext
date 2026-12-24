import unittest
from dataclasses import replace
from decimal import Decimal

import httpx

from .client import Credentials, Environment, check
from .evidence import Receipt, Verdict, compare


class TestProvider(unittest.TestCase):
    def test_oauth(self):
        env: Environment
        for env, host in (
            ("sandbox", "sandbox.safaricom.co.ke"),
            ("production", "api.safaricom.co.ke"),
        ):
            creds = Credentials(
                env,
                "111111",
                "key",
                "test-secret",
                "test-pass",
                production_enabled=env == "production",
            )

            def reply(request, host=host):
                self.assertEqual(request.url.host, host)
                self.assertEqual(request.url.scheme, "https")
                if request.method == "GET":
                    return httpx.Response(
                        200, json={"access_token": "sample", "expires_in": "3600"}
                    )
                return httpx.Response(200, json={"ResultCode": "0", "CheckoutRequestID": "Test"})

            fake = httpx.MockTransport(reply)
            if env == "production":
                self.assertEqual(
                    check(replace(creds, production_enabled=False), transport=fake), "invalid"
                )
            self.assertEqual(check(creds, transport=fake), "authenticated")
            self.assertEqual(check(creds, checkout_id="Test", transport=fake), "reported_success")
            self.assertNotIn("test-secret", repr(creds))

    def test_failures(self):
        creds = Credentials("sandbox", "111111", "key", "test-secret")

        def timeout(request):
            raise httpx.ReadTimeout("sensitive")

        self.assertEqual(check(creds, transport=httpx.MockTransport(timeout)), "unavailable")
        for code, expected in ((401, "unauthorized"), (200, "invalid")):
            fake = httpx.MockTransport(lambda r, code=code: httpx.Response(code, text="sensitive"))
            self.assertEqual(check(creds, transport=fake), expected)

    def test_evidence(self):
        receipt = Receipt("sandbox", "TEST01", "111111", Decimal("1.20"), "INV1")
        self.assertEqual(compare(receipt), Verdict.INCONCLUSIVE)
        self.assertEqual(compare(receipt, lookup=lambda *_: receipt), Verdict.INCONCLUSIVE)
        for changes in (
            {"transaction": "OTHER"},
            {"amount": Decimal("1.21")},
            {"shortcode": "222222"},
            {"reference": "INV2"},
            {"environment": "production"},
        ):
            self.assertEqual(
                compare(receipt, lookup=lambda *_, delta=changes: replace(receipt, **delta)),
                Verdict.CONFLICT,
            )
        self.assertEqual(compare(receipt, lookup=lambda *_: replace(receipt)), Verdict.VERIFIED)

    def test_missing_lookup_and_invalid_amounts(self):
        receipt = Receipt("sandbox", "TEST02", "111111", Decimal("2"), "INV2")
        self.assertEqual(compare(receipt, lookup=lambda *_: None), Verdict.INCONCLUSIVE)
        for amount in ("NaN", "Infinity", "-1", "0", "1.123"):
            with self.assertRaises(ValueError):
                replace(receipt, amount=Decimal(amount))

    def test_status_requires_an_exact_checkout_and_integer_code(self):
        creds = Credentials("sandbox", "111111", "key", "secret", "passkey")
        for payload, expected in (
            ({"ResultCode": False}, "invalid"),
            ({"ResultCode": 0.7}, "invalid"),
            ({"ResultCode": "0", "CheckoutRequestID": "Other"}, "invalid"),
            ({"ResultCode": "0", "ResponseCode": "1"}, "invalid"),
            ({"ResultCode": 4999}, "pending"),
            ({"ResultCode": "4999"}, "pending"),
            ({"ResultCode": 1032}, "reported_failure"),
            ({"ResultCode": 0}, "reported_success"),
        ):

            def reply(request, data=payload):
                if request.method == "GET":
                    return httpx.Response(200, json={"access_token": "sample", "expires_in": 3600})
                return httpx.Response(200, json={"CheckoutRequestID": "Test", **data})

            with self.subTest(payload=payload):
                self.assertEqual(
                    check(creds, checkout_id="Test", transport=httpx.MockTransport(reply)), expected
                )

    def test_malformed_authentication_never_reaches_status_query(self):
        creds = Credentials("sandbox", "111111", "key", "secret", "passkey")
        for body in (
            '{"access_token":true,"expires_in":3600}',
            '{"access_token":"A","access_token":"B","expires_in":10}',
            '{"access_token":"sample","expires_in":"nan"}',
        ):

            def reply(request, data=body):
                self.assertEqual(request.method, "GET")
                return httpx.Response(200, text=data)

            self.assertEqual(
                check(creds, checkout_id="Test", transport=httpx.MockTransport(reply)), "invalid"
            )

    def test_status_matches_both_original_request_ids(self):
        creds = Credentials("sandbox", "111111", "key", "secret", "passkey")
        self.assertEqual(check(creds, merchant_id="M1"), "invalid")
        for extra, expected in (
            ({}, "invalid"),
            ({"MerchantRequestID": "M2"}, "invalid"),
            ({"MerchantRequestID": "M1"}, "reported_failure"),
        ):

            def reply(request, fields=extra):
                if request.method == "GET":
                    return httpx.Response(200, json={"access_token": "sample", "expires_in": 3600})
                return httpx.Response(
                    200, json={"CheckoutRequestID": "C1", "ResultCode": "9999", **fields}
                )

            with self.subTest(extra=extra):
                result = check(
                    creds, checkout_id="C1", merchant_id="M1", transport=httpx.MockTransport(reply)
                )
                self.assertEqual(result, expected)

    def test_chunked_response_is_bounded_before_buffering(self):
        from .responses import MAX_RESPONSE_BYTES

        def chunks():
            yield b"x" * MAX_RESPONSE_BYTES
            yield b"x"
            self.fail("Read beyond the response limit")

        def reply(request):
            self.assertEqual(request.headers["Accept-Encoding"], "identity")
            return httpx.Response(200, content=chunks())

        creds = Credentials("sandbox", "111111", "key", "secret")
        self.assertEqual(check(creds, transport=httpx.MockTransport(reply)), "invalid")

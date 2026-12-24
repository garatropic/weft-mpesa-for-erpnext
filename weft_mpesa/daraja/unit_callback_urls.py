import unittest

from .callback_urls import callback_urls


class TestCallbackUrls(unittest.TestCase):
    def setUp(self):
        self.routes = {
            key: f"https://payments.example.org/hooks/{key}"
            for key in ("validation", "confirmation", "stk")
        }
        self.config = {
            "weft_sandbox_ingress": "b" * 64,
            "weft_sandbox_c2b": "one",
            "weft_sandbox_stk": "two",
            "weft_sandbox_callback_urls": self.routes,
        }

    def test_scope(self):
        self.assertEqual(
            set(callback_urls("one", "Sandbox", self.config)), {"validation", "confirmation"}
        )
        self.assertEqual(callback_urls("two", "Sandbox", self.config), {"stk": self.routes["stk"]})
        self.assertFalse(callback_urls("other", "Sandbox", self.config))
        self.assertFalse(callback_urls("one", "Production", self.config))
        del self.config["weft_sandbox_ingress"]
        self.assertFalse(callback_urls("one", "Sandbox", self.config))

    def test_invalid_pair(self):
        for url in (
            "",
            "http://payments.example.org/a",
            "https://127.0.0.1/a",
            "https://a.localhost/a",
            "https://user@payments.example.org/a",
            "https://payments.example.org/a?secret",
            "https://payments.example.org/" + "b" * 64,
            self.routes["confirmation"],
        ):
            self.routes["validation"] = url
            self.assertFalse(callback_urls("one", "Sandbox", self.config))


class TestRegistration(unittest.TestCase):
    def test_origin(self):
        from .callback_urls import public_origin

        for bad in (
            "https://evil.test",
            "https://a.localhost",
            "http://example.org",
            "https://example.org/x",
            "https://127.0.0.1",
            "https://user@example.org",
        ):
            self.assertFalse(public_origin(bad))
        self.assertEqual(public_origin("https://ERP.example.org/"), "https://erp.example.org")

    def test_registration(self):
        import json

        import httpx

        from .client import Credentials
        from .registration import register

        validation = "https://erp.example.org/check"
        confirmation = "https://erp.example.org/confirm"
        creds = Credentials("sandbox", "123456", "key", "secret")
        calls = []

        def reply(request):
            self.assertEqual(request.url.host, "sandbox.safaricom.co.ke")
            if request.method == "GET":
                return httpx.Response(200, json={"access_token": "sample", "expires_in": "3600"})
            self.assertEqual(request.url.path, "/mpesa/c2b/v1/registerurl")
            self.assertEqual(request.headers["Authorization"], "Bearer sample")
            self.assertEqual(
                json.loads(request.content),
                dict(
                    ShortCode="123456",
                    ResponseType="Cancelled",
                    ValidationURL=validation,
                    ConfirmationURL=confirmation,
                ),
            )
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(200, json={"ResponseDescription": "Success"})
            if len(calls) == 2:
                return httpx.Response(
                    200, json={"errorCode": "123", "ResponseDescription": "Success"}
                )
            raise httpx.ReadTimeout("private")

        for expected in ("Accepted", "Rejected", "Unknown"):
            self.assertEqual(
                register(
                    creds,
                    validation,
                    confirmation,
                    "Cancelled",
                    transport=httpx.MockTransport(reply),
                ).status,
                expected,
            )
        self.assertEqual(len(calls), 3)

import hashlib
import hmac
import json
import unittest

from tinker import ManagedCheckout, TinkerClient
from tinker.exceptions import ApiError, InvalidPayloadError


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


class FakeSession:
    def __init__(self):
        self.calls = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append(("POST", url, data))
        return FakeResponse(
            200,
            {
                "success": True,
                "data": {"token": "abc123", "expires_in": 3600},
                "meta": {
                    "request_id": "5b5b3526-8dc1-4f7b-9bb8-cdbfc8df4984",
                    "timestamp": "2026-02-11T22:52:45Z",
                    "environment": "sandbox",
                },
            },
        )

    def request(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append((method, url, json))
        self.last_headers = headers
        return FakeResponse(
            200,
            {
                "success": True,
                "data": {"paymentReference": "P123", "status": "pending"},
                "meta": {
                    "request_id": "meta-request",
                    "timestamp": "2026-02-11T22:52:45Z",
                    "environment": "sandbox",
                },
            },
        )


class Raw:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text
        self.headers = {}

    def json(self):
        return json.loads(self.text)


class RawSession:
    def __init__(self, status, text, token_status=200, token='{"token": "t"}'):
        self.response = Raw(status, text)
        self.token = Raw(token_status, token)

    def post(self, url, **_):
        return self.token

    def request(self, method, url, json=None, **_):
        self.body = json
        return self.response


def transactions(session):
    return TinkerClient("pk_test_123", "sk_test_123", session=session).transactions()


class SdkTests(unittest.TestCase):
    def test_initiate_wire_names_and_still_processing(self):
        session = RawSession(
            202,
            '{"success": true, "data": {"operation_id": "op", '
            '"execution_status": "processing", "retry_allowed": false}}',
        )
        result = transactions(session).initiate(
            {"productId": "p", "externalCustomerId": "c", "presentedOfferingId": "o"}
        )
        self.assertEqual(
            session.body,
            {
                "product_id": "p",
                "external_customer_id": "c",
                "presented_offering_id": "o",
            },
        )
        self.assertEqual(
            (result.operation_id, result.execution_status), ("op", "processing")
        )

    def test_non_json_success_is_invalid_and_empty_is_not(self):
        for session in (RawSession(200, "<html>"), RawSession(200, "", 200, "<html>")):
            with self.assertRaises(InvalidPayloadError):
                transactions(session).refunds("p")
        transactions(RawSession(200, "")).refunds("p")

    def test_token_failure_carries_status_and_code(self):
        envelope = '{"success": false, "error": {"code": "BAD", "details": {"a": 1}}}'
        for status in (401, 200):
            with self.assertRaises(ApiError) as raised:
                transactions(RawSession(200, "", status, envelope)).refunds("p")
            error = raised.exception
            self.assertEqual(
                (error.http_status, error.error_code, error.error_details),
                (status, "BAD", {"a": 1}),
            )
            self.assertEqual(error.details, json.loads(envelope))

    def test_contract_webhook_fields(self):
        handler = TinkerClient("pk_test_123", "sk_test_123", session=FakeSession()).webhooks()
        cases = (
            ("dispute", "dispute.opened", {"amount_minor": 1500, "amount_exponent": 3}),
            (
                "payment",
                "payment.updated",
                {
                    "observation_id": "o",
                    "attempt_id": "a",
                    "operation_id": "p",
                    "refunded_minor": 0,
                    "chargeback": False,
                },
            ),
            ("subscription", "subscription.renewed", {"quantity": 2, "unit_amount_minor": 2500}),
            ("invoice", "invoice.paid", {"external_customer_id": "c"}),
        )
        for source, event_type, data in cases:
            event = handler.handle({"source": source, "type": event_type, "data": data})
            for key, value in data.items():
                self.assertEqual(getattr(event.data, key), value, key)

    def test_authentication_failure_keeps_response_context(self):
        class Failing(FakeSession):
            def post(self, url, data=None, headers=None, timeout=None):
                response = FakeResponse(429, {"error": {"code": "RATE_LIMITED"}})
                response.headers = {"Retry-After": "5"}
                return response

        client = TinkerClient("pk_test_123", "sk_test_123", session=Failing())
        with self.assertRaises(ApiError) as raised:
            client.transactions().refunds("p")
        error = raised.exception
        self.assertEqual(
            (error.http_status, error.error_code, error.retry_after),
            (429, "RATE_LIMITED", "5"),
        )

    def test_sandbox_url_resolution(self):
        client = TinkerClient("pk_test_123", "sk_test_123", session=FakeSession())
        self.assertEqual(
            client.config.base_url, "https://sandbox-api.tinkerpayments.com/v1/"
        )

    def test_auth_meta_is_mapped(self):
        session = FakeSession()
        client = TinkerClient("pk_test_123", "sk_test_123", session=session)
        client.transactions().initiate({"amount": 100, "currency": "KES"})
        meta = client.get_last_auth_meta()
        self.assertIsNotNone(meta)
        self.assertEqual(meta.request_id, "5b5b3526-8dc1-4f7b-9bb8-cdbfc8df4984")
        self.assertEqual(meta.environment, "sandbox")

    def test_wallet_payment_method_and_client_secret(self):
        session = FakeSession()
        session.request = lambda method, url, headers=None, json=None, timeout=None: (
            session.calls.append((method, url, json))
            or FakeResponse(
                200,
                {
                    "success": True,
                    "data": {
                        "paymentReference": "pi_123",
                        "status": "pending",
                        "authorizationUrl": None,
                        "clientSecret": "pi_123_secret_abc",
                        "publishableKey": "pk_test_stripe",
                    },
                    "meta": {},
                },
            )
        )
        client = TinkerClient("pk_test_123", "sk_test_123", session=session)
        transaction = client.transactions().initiate(
            {"amount": 100, "currency": "USD", "gateway": "stripe", "paymentMethod": "apple_pay"}
        )
        self.assertEqual(session.calls[-1][2]["paymentMethod"], "apple_pay")
        self.assertEqual(transaction.initiation_data["clientSecret"], "pi_123_secret_abc")
        self.assertEqual(transaction.initiation_data["publishableKey"], "pk_test_stripe")

    def test_webhook_signature_verification(self):
        client = TinkerClient("pk_live_123", "sk_live_123", session=FakeSession())
        secret = "whsec_123"
        payload = {
            "id": "evt_123",
            "type": "payment.completed",
            "source": "payment",
            "timestamp": "2026-02-11T22:52:45Z",
            "data": {
                "id": "pay_1",
                "status": "success",
                "reference": "REF1",
                "amount": 100,
                "currency": "KES",
                "channel": "card",
                "created_at": "2026-02-11T22:52:45Z",
            },
            "meta": {"app_id": "app_123", "version": "1.0"},
        }

        raw = json.dumps(
            {
                "id": payload["id"],
                "type": payload["type"],
                "source": payload["source"],
                "timestamp": payload["timestamp"],
                "data": dict(sorted(payload["data"].items())),
                "meta": dict(sorted(payload["meta"].items())),
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )

        payload["security"] = {
            "algorithm": "HMAC-SHA256",
            "signature": "sha256="
            + hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest(),
        }

        self.assertTrue(client.webhooks().verify_signature(payload, secret))

    def test_payment_webhook_country_and_unknown_status(self):
        handler = TinkerClient("pk", "sk", session=FakeSession()).webhooks()
        base = {"id": "p", "status": "authorised", "reference": "R", "amount": 1}
        for data, country in (({**base, "country": "DE"}, "DE"), (base, None)):
            event = handler.handle(
                {
                    "id": "e",
                    "type": "payment.updated",
                    "source": "payment",
                    "timestamp": "t",
                    "data": data,
                }
            )
            self.assertEqual(event.data.country, country)
            self.assertEqual(event.data.status, "authorised")

    def test_dispute_webhooks_parse_both_shapes(self):
        handler = TinkerClient("pk", "sk", session=FakeSession()).webhooks()

        def make(kind, data):
            return handler.handle(
                {"id": "e", "type": kind, "source": "dispute", "timestamp": "t", "data": data}
            )

        opened = make(
            "dispute.opened",
            {
                "dispute_case_id": "d1",
                "occurred_at": "2026-12-07T10:00:00Z",
                "normalized_case_status": "open",
                "deadline_at": None,
                "amount_minor": 5000,
                "currency": "KES",
            },
        )
        self.assertTrue(opened.is_dispute_event())
        self.assertEqual(
            (opened.data.dispute_case_id, opened.data.amount_minor, opened.data.deadline_at),
            ("d1", 5000, None),
        )
        pending = make(
            "dispute.accept_pending",
            {
                "dispute_case_id": "d1",
                "submission_id": "s1",
                "submission_type": "accept",
                "submission_status": "pending",
                "normalized_case_status": "open",
            },
        )
        self.assertEqual(pending.data.submission_id, "s1")
        self.assertIsNone(pending.data.amount_minor)

    def test_payment_webhook_keeps_refund_and_managed_fields(self):
        handler = TinkerClient("pk", "sk", session=FakeSession()).webhooks()

        def make(data):
            return handler.handle(
                {"id": "e", "type": "payment.updated", "source": "payment", "timestamp": "t", "data": data}
            ).data

        refunded = make({"id": "p", "refunded_amount": 40, "refund": {"id": "r1"}})
        self.assertEqual((refunded.refunded_amount, refunded.refund["id"]), (40.0, "r1"))
        managed = make(
            {"payment_id": "p9", "subscription_id": "s1", "external_customer_id": "c1"}
        )
        self.assertEqual(
            (managed.id, managed.subscription_id, managed.external_customer_id),
            ("p9", "s1", "c1"),
        )

    def test_initiate_sends_optional_idempotency_key(self):
        session = FakeSession()
        transactions = TinkerClient("pk", "sk", session=session).transactions()
        transactions.initiate({"amount": 1}, "key-1")
        self.assertEqual(session.last_headers["Idempotency-Key"], "key-1")
        transactions.initiate({"amount": 1})
        self.assertNotIn("Idempotency-Key", session.last_headers)
        for expected in (InvalidPayloadError, ValueError):
            with self.assertRaises(expected):
                transactions.initiate({"amount": 1}, " ")

    def test_subscription_ids_are_escaped_and_checkout_sends_entitlements(self):
        session = FakeSession()
        subscriptions = TinkerClient("pk", "sk", session=session).subscriptions()
        subscriptions.cancel("a/b")
        subscriptions.uncancel("a/b")
        self.assertTrue(session.calls[-2][1].endswith("/subscriptions/a%2Fb/cancel"))
        self.assertTrue(session.calls[-1][1].endswith("/subscriptions/a%2Fb/uncancel"))
        base = dict(
            external_customer_id="c", email="e@x.com", name="n", currency="USD",
            unit_amount=1, quantity=1, interval="month", return_url="https://x.com", idempotency_key="k",
        )
        self.assertNotIn("entitlements", ManagedCheckout(**base).to_dict())
        self.assertEqual(ManagedCheckout(**base, entitlements=["pro"]).to_dict()["entitlements"], ["pro"])

    def test_signature_matches_go_float_encoding(self):
        secret = "whsec"
        encoded = (
            '{"id":"e","type":"payment.updated","source":"payment","timestamp":"t",'
            '"data":{"a":2e-7,"big":1e+21,"i":10,"mid":0.00001,"n":100.5,"z":0},"meta":{}}'
        )
        signed = {
            "id": "e",
            "type": "payment.updated",
            "source": "payment",
            "timestamp": "t",
            "data": {"a": 2e-07, "big": 1e21, "mid": 1e-5, "n": 100.5, "i": 10, "z": 0.0},
            "meta": {},
            "security": {
                "algorithm": "HMAC-SHA256",
                "signature": "sha256="
                + hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest(),
            },
        }
        handler = TinkerClient("pk", "sk", session=FakeSession()).webhooks()
        self.assertTrue(handler.verify_signature(signed, secret))


if __name__ == "__main__":
    unittest.main()

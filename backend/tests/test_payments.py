"""Payment authenticity, server prices, concurrent delivery and refund ledger tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from main import app
from routers.jobs import get_current_user
from services.payment_service import PaymentService, PaymentError, settings
from test_admin_codes import Database, transactional


class PaymentTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.data[("users", "owner")] = {"credits": 3, "plan": "free", "isPaid": False}
        self.order = {"userId": "owner", "orderId": "order_test1234", "amount": 9900,
                      "currency": "INR", "credits": 10, "status": "created", "grantedCredits": 0}
        self.db.data[("payment_orders", "order_test1234")] = deepcopy(self.order)
        self.payment = {"id": "pay_test1234", "order_id": "order_test1234", "amount": 9900,
                        "currency": "INR", "captured": True, "status": "captured", "amount_refunded": 0}
        self.addCleanup(patch.stopall)
        patch("firebase_admin.firestore.client", return_value=self.db).start()
        patch("firebase_admin.firestore.transactional", side_effect=transactional).start()
        patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_test_fake", "RAZORPAY_KEY_SECRET": "test-secret",
            "RAZORPAY_WEBHOOK_SECRET": "test-webhook", "PAYMENTS_ENABLED": "true", "PAYMENTS_LIVE_ENABLED": "false",
            "BUSINESS_NAME": "Test merchant", "SUPPORT_EMAIL": "test@example.invalid",
            "CREDIT_PACKS_JSON": json.dumps([{"id": "starter", "name": "Starter", "credits": 10, "amount": 9900}])}).start()
        self.gateway = patch("services.payment_service.gateway", return_value=self.payment).start()

    def signature(self):
        return hmac.new(b"test-secret", b"order_test1234|pay_test1234", hashlib.sha256).hexdigest()

    def test_catalog_never_exposes_secrets_and_live_needs_explicit_enable(self):
        self.assertTrue(settings()["enabled"])
        self.assertNotIn("test-secret", json.dumps(PaymentService.catalog()))
        with patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_live_fake"}):
            self.assertFalse(settings()["enabled"])
        with patch.dict(os.environ, {"CREDIT_PACKS_JSON": "bad json"}):
            self.assertFalse(settings()["enabled"])

    def test_order_uses_only_configured_server_price(self):
        self.gateway.return_value = {"id": "order_new1234", "amount": 9900, "currency": "INR"}
        result = PaymentService.create_order("owner", "starter")
        self.assertEqual(result["amount"], 9900)
        self.assertEqual(self.gateway.call_args.args[2]["amount"], 9900)
        self.assertEqual(self.db.data[("payment_orders", "order_new1234")]["credits"], 10)
        with self.assertRaises(PaymentError):
            PaymentService.create_order("owner", "invented")

    def test_invalid_signature_or_another_owner_cannot_credit(self):
        for owner, signature in [("owner", "0"*64), ("other", self.signature())]:
            with self.subTest(owner=owner), self.assertRaises(PaymentError):
                PaymentService.verify(owner, "order_test1234", "pay_test1234", signature)
        self.gateway.assert_not_called()
        self.assertEqual(self.db.data[("users", "owner")]["credits"], 3)

    def test_verified_capture_grants_finite_credits_and_watermark_free(self):
        result = PaymentService.verify("owner", "order_test1234", "pay_test1234", self.signature())
        self.assertEqual(result["credits_remaining"], 13)
        profile = self.db.data[("users", "owner")]
        self.assertTrue(profile["watermarkFree"])
        self.assertFalse(profile["isPaid"])  # Must not accidentally grant unlimited uploads.
        self.assertEqual(profile["plan"], "credits")

    def test_wrong_amount_currency_order_or_uncaptured_payment_is_rejected(self):
        for change in ({"amount": 100}, {"currency": "USD"}, {"captured": False},
                       {"status": "authorized"}, {"order_id": "order_other1234"}):
            self.gateway.return_value = {**self.payment, **change}
            with self.subTest(change=change), self.assertRaises(PaymentError):
                PaymentService.verify("owner", "order_test1234", "pay_test1234", self.signature())
        self.assertEqual(self.db.data[("users", "owner")]["credits"], 3)

    def test_concurrent_callback_and_webhook_grant_only_once(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: PaymentService.reconcile(self.payment), range(12)))
        self.assertEqual(sum(r["credits_added"] for r in results), 10)
        self.assertEqual(self.db.data[("users", "owner")]["credits"], 13)
        self.assertEqual(len([p for p in self.db.data if p[0] == "payments"]), 1)

    def test_refund_is_reversed_once_and_stale_capture_cannot_regrant(self):
        PaymentService.reconcile(self.payment)
        self.db.data[("users", "owner")]["credits"] = 1  # Credits already consumed.
        refunded = {**self.payment, "status": "refunded", "amount_refunded": 9900}
        self.assertEqual(PaymentService.reconcile(refunded)["credits_added"], -10)
        self.assertEqual(PaymentService.reconcile(refunded)["credits_added"], 0)
        self.assertEqual(PaymentService.reconcile(self.payment)["credits_added"], 0)
        self.assertEqual(self.db.data[("users", "owner")]["credits"], -9)

    def test_partial_refund_rounds_credits_and_uses_cumulative_amount(self):
        PaymentService.reconcile(self.payment)
        self.assertEqual(PaymentService.reconcile({**self.payment, "amount_refunded": 1000})["credits_added"], -2)
        self.assertEqual(PaymentService.reconcile({**self.payment, "amount_refunded": 1000})["credits_added"], 0)
        self.assertEqual(PaymentService.reconcile({**self.payment, "amount_refunded": 2000})["credits_added"], -1)

    def test_second_payment_for_same_order_is_not_credited(self):
        PaymentService.reconcile(self.payment)
        with self.assertRaises(PaymentError):
            PaymentService.reconcile({**self.payment, "id": "pay_second1234"})
        self.assertEqual(self.db.data[("users", "owner")]["credits"], 13)

    def test_webhook_requires_signature_over_exact_raw_bytes(self):
        raw = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_test1234"}}}}).encode()
        signature = hmac.new(b"test-webhook", raw, hashlib.sha256).hexdigest()
        with self.assertRaises(PaymentError):
            PaymentService.webhook(raw+b" ", signature)
        with self.assertRaises(PaymentError):
            PaymentService.webhook(raw, "é"*64)
        result = PaymentService.webhook(raw, signature)
        self.assertEqual(result["credits_added"], 10)
        self.assertEqual(PaymentService.webhook(raw, signature)["credits_added"], 0)

    def test_status_recovers_a_lost_browser_callback(self):
        self.gateway.return_value = {"items": [self.payment]}
        self.assertEqual(PaymentService.check("owner", "order_test1234")["credits_added"], 10)
        self.assertEqual(PaymentService.check("owner", "order_test1234")["credits_added"], 0)

    def test_route_requires_auth_and_rejects_browser_amount_override(self):
        client = TestClient(app)
        self.assertEqual(client.post("/api/v1/billing/orders", json={"pack_id": "starter"}).status_code, 401)
        app.dependency_overrides[get_current_user] = lambda: {"uid": "owner"}
        self.addCleanup(app.dependency_overrides.clear)
        response = client.post("/api/v1/billing/orders", json={"pack_id": "starter", "amount": 1, "credits": 999})
        self.assertEqual(response.status_code, 422)
        self.gateway.assert_not_called()

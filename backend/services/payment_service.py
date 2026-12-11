"""Razorpay orders, verified capture and idempotent credit/refund reconciliation."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
import re
import uuid

import httpx
from firebase_admin import firestore
from pydantic import BaseModel, ConfigDict, Field, StrictInt


class PaymentError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class CreditPack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_-]{2,40}$")
    name: str = Field(min_length=1, max_length=60)
    credits: StrictInt = Field(ge=1, le=100000)
    amount: StrictInt = Field(ge=100, le=100000000)  # INR paise, never browser pricing


def settings() -> dict:
    try:
        packs = [CreditPack.model_validate(p).model_dump() for p in json.loads(os.getenv("CREDIT_PACKS_JSON", "[]"))]
        if len({p["id"] for p in packs}) != len(packs):
            raise ValueError("Duplicate credit pack")
    except (ValueError, TypeError):
        packs = []
    key = os.getenv("RAZORPAY_KEY_ID", "")
    mode = "live" if key.startswith("rzp_live_") else "test"
    enabled = (os.getenv("PAYMENTS_ENABLED", "false").lower() == "true" and bool(packs)
               and key.startswith(("rzp_test_", "rzp_live_"))
               and bool(os.getenv("RAZORPAY_KEY_SECRET")) and bool(os.getenv("RAZORPAY_WEBHOOK_SECRET"))
               and bool(os.getenv("BUSINESS_NAME", "").strip())
               and bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", os.getenv("SUPPORT_EMAIL", ""))))
    if mode == "live" and os.getenv("PAYMENTS_LIVE_ENABLED", "false").lower() != "true":
        enabled = False
    return {"enabled": enabled, "mode": mode, "packs": packs, "key_id": key}


def gateway(method: str, path: str, payload: dict | None = None) -> dict:
    try:
        response = httpx.request(method, "https://api.razorpay.com/v1/" + path,
            auth=(os.getenv("RAZORPAY_KEY_ID", ""), os.getenv("RAZORPAY_KEY_SECRET", "")),
            json=payload, timeout=25)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise PaymentError(502, "Payment provider is temporarily unavailable. Check payment status before trying again.") from exc


def order_ref(order_id: str):
    if not re.fullmatch(r"order_[A-Za-z0-9]{4,80}", order_id):
        raise PaymentError(400, "Invalid payment order.")
    return firestore.client().collection("payment_orders").document(order_id)


def owned_order(uid: str, order_id: str) -> dict:
    snap = order_ref(order_id).get()
    if not snap.exists:
        raise PaymentError(404, "Payment order not found.")
    data = snap.to_dict()
    if data.get("userId") != uid:
        raise PaymentError(403, "Access denied.")
    return data


class PaymentService:
    @staticmethod
    def catalog() -> dict:
        config = settings()
        return {k: config[k] for k in ("enabled", "mode", "packs")}

    @staticmethod
    def create_order(uid: str, pack_id: str) -> dict:
        config = settings()
        if not config["enabled"]:
            raise PaymentError(503, "Payments are not available yet. No money has been charged.")
        pack = next((p for p in config["packs"] if p["id"] == pack_id), None)
        if not pack:
            raise PaymentError(400, "Choose an available credit pack.")
        user = firestore.client().collection("users").document(uid).get()
        if not user.exists:
            raise PaymentError(409, "Sign in again to finish creating your account.")
        remote = gateway("POST", "orders", {"amount": pack["amount"], "currency": "INR",
            "receipt": "ks_" + uuid.uuid4().hex, "notes": {"product": "klipshort_credits", "pack_id": pack_id}})
        if remote.get("amount") != pack["amount"] or remote.get("currency") != "INR":
            raise PaymentError(502, "Payment order could not be verified. Please retry.")
        ref = order_ref(remote.get("id", ""))
        ref.create({"userId": uid, "orderId": remote["id"], "packId": pack_id,
                    "amount": pack["amount"], "currency": "INR", "credits": pack["credits"],
                    "mode": config["mode"], "status": "created", "grantedCredits": 0,
                    "createdAt": datetime.now(timezone.utc)})
        return {"order_id": remote["id"], "key_id": config["key_id"], "amount": pack["amount"],
                "currency": "INR", "credits": pack["credits"], "mode": config["mode"]}

    @staticmethod
    def reconcile(payment: dict) -> dict:
        """One transaction grants capture credits or reverses refunded credits.

        Browser callback, webhook retries and payment-status recovery share the
        same ledger. A spent-credit refund may leave a negative balance, preventing
        further uploads until replenished, instead of granting free service.
        """
        order_id, payment_id = payment.get("order_id", ""), payment.get("id", "")
        if not re.fullmatch(r"pay_[A-Za-z0-9]{4,80}", payment_id):
            raise PaymentError(400, "Invalid payment identifier.")
        if payment.get("status") not in ("captured", "refunded") or payment.get("captured") is not True:
            raise PaymentError(409, "Payment has not been captured yet. Check its status again shortly.")
        ref = order_ref(order_id)
        db = firestore.client()
        ledger_ref = db.collection("payments").document(payment_id)

        @firestore.transactional
        def settle(tx):
            order_snap = ref.get(transaction=tx)
            if not order_snap.exists:
                raise PaymentError(404, "Payment order not found.")
            order = order_snap.to_dict()
            user_ref = db.collection("users").document(order["userId"])
            user_snap = user_ref.get(transaction=tx)
            ledger = ledger_ref.get(transaction=tx)
            if not user_snap.exists:
                raise PaymentError(409, "Account profile unavailable. Contact support with the order ID.")
            if payment.get("amount") != order["amount"] or payment.get("currency") != order["currency"]:
                raise PaymentError(400, "Payment amount or currency does not match this order.")
            refunded = payment.get("amount_refunded", 0)
            if type(refunded) is not int or not 0 <= refunded <= order["amount"]:
                raise PaymentError(400, "Invalid payment refund amount.")
            if order.get("paymentId") and order["paymentId"] != payment_id:
                raise PaymentError(409, "This order was already fulfilled by another payment.")
            if ledger.exists and ledger.to_dict().get("orderId") != order_id:
                raise PaymentError(409, "Payment was already assigned to another order.")
            # Ignore stale captured events arriving after newer refund events.
            refunded = max(refunded, order.get("refundedAmount", 0))
            target = order["credits"] - math.ceil(refunded * order["credits"] / order["amount"])
            delta = target - order.get("grantedCredits", 0)
            profile = user_snap.to_dict()
            balance = profile.get("credits", 0) + delta
            changes = {"credits": balance}
            if target > 0:
                changes["watermarkFree"] = True
                if profile.get("plan", "free") == "free":
                    changes["plan"] = "credits"
            tx.update(user_ref, changes)
            state = "refunded" if refunded == order["amount"] else "partially_refunded" if refunded else "paid"
            record = {"orderId": order_id, "userId": order["userId"], "paymentId": payment_id,
                      "amount": order["amount"], "currency": order["currency"], "netCredits": target,
                      "refundedAmount": refunded, "status": state, "updatedAt": datetime.now(timezone.utc)}
            if ledger.exists:
                tx.update(ledger_ref, record)
            else:
                tx.create(ledger_ref, record)
            tx.update(ref, {"status": state, "paymentId": payment_id, "grantedCredits": target,
                            "refundedAmount": refunded, "updatedAt": datetime.now(timezone.utc)})
            return {"order_id": order_id, "status": state, "credits_remaining": balance,
                    "credits_added": delta, "credits_purchased": target}
        return settle(db.transaction())

    @classmethod
    def verify(cls, uid: str, order_id: str, payment_id: str, signature: str) -> dict:
        order = owned_order(uid, order_id)
        secret = os.getenv("RAZORPAY_KEY_SECRET", "")
        if not secret:
            raise PaymentError(503, "Payment verification is unavailable. Contact support with your order ID.")
        expected = hmac.new(secret.encode(), (order["orderId"] + "|" + payment_id).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise PaymentError(400, "Payment signature is invalid.")
        if not re.fullmatch(r"pay_[A-Za-z0-9]{4,80}", payment_id):
            raise PaymentError(400, "Invalid payment identifier.")
        payment = gateway("GET", "payments/" + payment_id)
        if payment.get("order_id") != order_id:
            raise PaymentError(400, "Payment belongs to a different order.")
        return cls.reconcile(payment)

    @classmethod
    def check(cls, uid: str, order_id: str) -> dict:
        owned_order(uid, order_id)
        payments = gateway("GET", "orders/" + order_id + "/payments").get("items", [])
        captured = next((p for p in payments if p.get("order_id") == order_id
                         and p.get("status") in ("captured", "refunded") and p.get("captured") is True), None)
        if captured:
            return cls.reconcile(captured)
        return {"order_id": order_id, "status": "pending", "credits_added": 0}

    @classmethod
    def webhook(cls, raw: bytes, signature: str) -> dict:
        secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
        if not secret:
            raise PaymentError(503, "Payment webhook is not configured.")
        if not re.fullmatch(r"[a-f0-9]{64}", signature):
            raise PaymentError(400, "Invalid webhook signature.")
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise PaymentError(400, "Invalid webhook signature.")
        try:
            event = json.loads(raw)
        except ValueError as exc:
            raise PaymentError(400, "Invalid webhook payload.") from exc
        if not isinstance(event, dict):
            raise PaymentError(400, "Invalid webhook payload.")
        if event.get("event") not in ("payment.captured", "order.paid", "refund.processed"):
            return {"status": "ignored"}
        payload = event.get("payload", {})
        payment_id = (payload.get("refund", {}).get("entity", {}).get("payment_id")
                      if event["event"] == "refund.processed" else payload.get("payment", {}).get("entity", {}).get("id"))
        if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9]{4,80}", payment_id):
            raise PaymentError(400, "Webhook payment identifier missing.")
        payment = gateway("GET", "payments/" + payment_id)
        ref = order_ref(payment.get("order_id", ""))
        if not ref.get().exists:
            return {"status": "ignored"}  # Another product may share this merchant account.
        return cls.reconcile(payment)


payments = PaymentService()

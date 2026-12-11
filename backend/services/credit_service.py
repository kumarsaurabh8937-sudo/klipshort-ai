"""Credit management — all writes via Firebase Admin SDK (server-side only)."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from firebase_admin import firestore
from google.api_core.exceptions import AlreadyExists

logger = logging.getLogger(__name__)
FREE_TRIAL_CREDITS = int(os.getenv("FREE_TRIAL_CREDITS", "3"))


class CreditService:
    @staticmethod
    def is_unlimited(data: dict, db=None, transaction=None) -> bool:
        """Resolve promo entitlements against the code's current revocation state."""
        if data.get("role") == "admin" or data.get("isPaid", False) or data.get("unlimited", False):
            return True
        code_names = data.get("unlimitedPromoCodes", [])
        if not code_names:
            return False
        db = db or firestore.client()
        for code in code_names:
            snap = db.collection("promo_codes").document(code).get(transaction=transaction)
            if snap.exists:
                promo = snap.to_dict()
                if promo.get("active") is True and promo.get("unlimited") is True:
                    return True
        return False

    @staticmethod
    def _ref(uid: str):
        return firestore.client().collection("users").document(uid)

    @classmethod
    def get_balance(cls, uid: str) -> dict:
        doc = cls._ref(uid).get()
        if not doc.exists:
            raise ValueError(f"User {uid} not found")
        d = doc.to_dict()
        return {
            "credits": d.get("credits", 0), "is_paid": d.get("isPaid", False),
            "plan": d.get("plan", "free"), "role": d.get("role", "user"),
            "unlimited": cls.is_unlimited(d),
            "watermark_free": d.get("watermarkFree", d.get("isPaid", False)),
        }

    @classmethod
    def has_credits(cls, uid: str) -> bool:
        bal = cls.get_balance(uid)
        return bal["unlimited"] or bal["credits"] > 0

    @classmethod
    def deduct_credit(cls, uid: str, job_id: str | None = None) -> int:
        """Atomic credit deduction. Returns new balance."""
        db  = firestore.client()
        ref = cls._ref(uid)
        charge_ref = ref.collection("credit_charges").document(job_id) if job_id else None

        @firestore.transactional
        def _tx(tx, ref):
            snap = ref.get(transaction=tx)
            if not snap.exists:
                raise ValueError(f"User {uid} not found")
            d = snap.to_dict()
            if charge_ref is not None and charge_ref.get(transaction=tx).exists:
                return d.get("credits", 0)
            if cls.is_unlimited(d, db, tx):
                if charge_ref is not None:
                    tx.create(charge_ref, {"amount": 0, "refunded": False})
                return d.get("credits", 0)
            current = d.get("credits", 0)
            if current <= 0:
                raise ValueError("Insufficient credits")
            new = current - 1
            tx.update(ref, {"credits": new, "last_used": datetime.now(timezone.utc)})
            if charge_ref is not None:
                tx.create(charge_ref, {"amount": 1, "refunded": False})
            return new

        return _tx(db.transaction(), ref)

    @classmethod
    def refund_credit(cls, uid: str, job_id: str | None = None) -> int:
        db = firestore.client()
        ref = cls._ref(uid)
        charge_ref = ref.collection("credit_charges").document(job_id) if job_id else None

        @firestore.transactional
        def _tx(tx):
            doc = ref.get(transaction=tx)
            if not doc.exists:
                return 0
            d = doc.to_dict()
            charge = charge_ref.get(transaction=tx) if charge_ref is not None else None
            if charge is not None and charge.exists:
                charge_data = charge.to_dict()
                if not charge_data.get("amount") or charge_data.get("refunded"):
                    return d.get("credits", 0)
                tx.update(charge_ref, {"refunded": True})
            elif charge_ref is not None or cls.is_unlimited(d, db, tx):
                return d.get("credits", 0)
            new = d.get("credits", 0) + 1
            tx.update(ref, {"credits": new})
            return new

        return _tx(db.transaction())

    @classmethod
    def reserve_job(cls, uid: str, job_id: str, job: dict | None = None) -> int:
        """Atomically create a job and its charge, or reserve a failed-job retry.

        Concurrent retry clicks cannot enqueue two charged attempts. All reads,
        including promo entitlements, precede writes as required by Firestore.
        """
        db = firestore.client()
        user_ref = cls._ref(uid)
        job_ref = db.collection("jobs").document(job_id)
        charge_ref = user_ref.collection("credit_charges").document(job_id)

        @firestore.transactional
        def reserve(tx):
            user = user_ref.get(transaction=tx)
            existing = job_ref.get(transaction=tx)
            charge = charge_ref.get(transaction=tx)
            if not user.exists:
                raise ValueError("User profile not found")
            data = user.to_dict()
            if job is None:
                if not existing.exists or existing.to_dict().get("userId") != uid:
                    raise ValueError("Job not found")
                if existing.to_dict().get("status") != "failed":
                    raise ValueError("Only failed jobs can be retried")
                if existing.to_dict().get("refundPending"):
                    raise ValueError("The failure refund is still being finalized. Please retry shortly.")
            elif existing.exists:
                raise ValueError("Job already exists")
            unlimited = cls.is_unlimited(data, db, tx)
            old_charge = charge.to_dict() if charge.exists else {}
            # A previously charged, unrefunded job must never be charged twice.
            amount = 0 if unlimited else 1
            debit = amount if not old_charge or old_charge.get("refunded") or not old_charge.get("amount") else 0
            balance = data.get("credits", 0)
            if debit and balance < debit:
                raise ValueError("Insufficient credits")
            if debit:
                tx.update(user_ref, {"credits": balance - debit,
                                     "last_used": datetime.now(timezone.utc)})
            record = {"amount": amount if debit or not old_charge else old_charge.get("amount", 0),
                      "refunded": False}
            if charge.exists:
                tx.update(charge_ref, record)
            else:
                tx.create(charge_ref, record)
            if job is not None:
                tx.create(job_ref, job)
            else:
                tx.update(job_ref, {"status": "queued", "progress": 0, "stageIndex": 0,
                                   "step": "Queued for retry…", "errorMessage": None,
                                   "retryAt": None, "retryCount": 0, "clips": [],
                                   "updatedAt": datetime.now(timezone.utc)})
            return balance - debit

        return reserve(db.transaction())

    @classmethod
    def initialize_user(cls, uid: str, email: str | None, display_name: str | None) -> None:
        ref = cls._ref(uid)
        if ref.get().exists:
            return
        try:
            ref.create({
                "uid": uid, "email": email, "displayName": display_name,
                "credits": FREE_TRIAL_CREDITS, "isPaid": False, "plan": "free",
                "role": "user", "unlimited": False, "unlimitedPromoCodes": [],
                "createdAt": datetime.now(timezone.utc), "totalJobsCreated": 0,
            })
        except AlreadyExists:
            return  # Another sign-in or redemption initialized the user first.
        logger.info(f"New user {uid} — {FREE_TRIAL_CREDITS} free credits granted")


credits = CreditService()

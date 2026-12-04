"""Server-only promo codes, atomic redemption, and administrative grants."""

from datetime import datetime, timezone

from firebase_admin import firestore
from google.api_core.exceptions import AlreadyExists

from models.schemas import AdminUserRecord, CreatePromoCode, PromoCodeRecord, UpdateUserAccess
from services.credit_service import CreditService


class ManagementError(ValueError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code


class PromoService:
    @staticmethod
    def _code_record(snap) -> PromoCodeRecord:
        return PromoCodeRecord(code=snap.id, **{
            key: value for key, value in snap.to_dict().items()
            if key in PromoCodeRecord.model_fields and key != "code"
        })

    @staticmethod
    def _user_record(snap, db) -> AdminUserRecord:
        data = snap.to_dict()
        return AdminUserRecord(
            uid=snap.id, email=data.get("email"), display_name=data.get("displayName"),
            role=data.get("role", "user"), credits=data.get("credits", 0),
            is_paid=data.get("isPaid", False), plan=data.get("plan", "free"),
            unlimited=CreditService.is_unlimited(data, db), created_at=data.get("createdAt"),
        )

    @classmethod
    def create_code(cls, payload: CreatePromoCode, actor: str) -> PromoCodeRecord:
        ref = firestore.client().collection("promo_codes").document(payload.code)
        data = payload.model_dump()
        data.update(created_at=datetime.now(timezone.utc), created_by=actor, redemption_count=0)
        try:
            ref.create(data)
        except AlreadyExists:
            raise ManagementError(409, "That code already exists. Use a different code.")
        return PromoCodeRecord(**data)

    @classmethod
    def list_codes(cls) -> list[PromoCodeRecord]:
        return [cls._code_record(snap) for snap in firestore.client().collection("promo_codes").stream()]

    @classmethod
    def list_users(cls) -> list[AdminUserRecord]:
        db = firestore.client()
        return [cls._user_record(snap, db) for snap in db.collection("users").stream()]

    @classmethod
    def revoke_code(cls, code: str, actor: str) -> PromoCodeRecord:
        db = firestore.client()
        ref = db.collection("promo_codes").document(code)

        @firestore.transactional
        def _tx(tx):
            snap = ref.get(transaction=tx)
            if not snap.exists:
                raise ManagementError(404, "Code not found.")
            data = snap.to_dict()
            if data.get("active"):
                data.update(active=False, revoked_at=datetime.now(timezone.utc), revoked_by=actor)
                tx.update(ref, {k: data[k] for k in ("active", "revoked_at", "revoked_by")})
            return PromoCodeRecord(**data)

        return _tx(db.transaction())

    @classmethod
    def update_access(cls, uid: str, payload: UpdateUserAccess, actor: str) -> AdminUserRecord:
        db = firestore.client()
        ref = db.collection("users").document(uid)

        @firestore.transactional
        def _tx(tx):
            snap = ref.get(transaction=tx)
            if not snap.exists:
                raise ManagementError(404, "User not found.")
            data = snap.to_dict()
            if payload.unlimited is False and data.get("role") == "admin":
                raise ManagementError(409, "Admins always have unlimited access. Change their role in Firestore first.")
            changes = {"accessUpdatedAt": datetime.now(timezone.utc), "accessUpdatedBy": actor}
            if payload.credits is not None:
                changes["credits"] = data.get("credits", 0) + payload.credits
            if payload.unlimited is not None:
                changes["unlimited"] = payload.unlimited
                if not payload.unlimited:
                    changes.update(unlimitedPromoCodes=[], isPaid=False, plan="free")
            tx.update(ref, changes)

        _tx(db.transaction())
        return cls._user_record(ref.get(), db)

    @staticmethod
    def redeem(uid: str, code: str) -> dict:
        db = firestore.client()
        code_ref = db.collection("promo_codes").document(code)
        user_ref = db.collection("users").document(uid)
        redemption_ref = code_ref.collection("redemptions").document(uid)

        @firestore.transactional
        def _tx(tx):
            # All reads precede writes. A racing revoke or redemption forces a retry.
            promo_snap = code_ref.get(transaction=tx)
            user_snap = user_ref.get(transaction=tx)
            redeemed = redemption_ref.get(transaction=tx)
            if not promo_snap.exists or promo_snap.to_dict().get("active") is not True:
                raise ManagementError(400, "This code is invalid or has been revoked.")
            if not user_snap.exists:
                raise ManagementError(404, "User not found.")
            if redeemed.exists:
                raise ManagementError(409, "You have already redeemed this code.")
            promo, user = promo_snap.to_dict(), user_snap.to_dict()
            changes = {"credits": user.get("credits", 0) + promo.get("credits", 0)}
            if promo.get("unlimited"):
                changes["unlimitedPromoCodes"] = list(dict.fromkeys([*user.get("unlimitedPromoCodes", []), code]))
            tx.update(user_ref, changes)
            tx.create(redemption_ref, {
                "uid": uid, "code": code, "credits": promo.get("credits", 0),
                "unlimited": promo.get("unlimited", False), "redeemed_at": datetime.now(timezone.utc),
            })
            tx.update(code_ref, {"redemption_count": promo.get("redemption_count", 0) + 1})

        _tx(db.transaction())
        return CreditService.get_balance(uid)


promos = PromoService()

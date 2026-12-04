"""Admin routes protected by a server secret or a verified Firebase admin user."""

from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import firestore

from models.schemas import AdminUserRecord, CleanupResponse, CodeInput, CreatePromoCode, PromoCodeRecord, UpdateUserAccess
from services.promo_service import ManagementError, promos
from tasks.cleanup import trigger_cleanup
from utils.firebase_auth import verify_firebase_token

logger       = logging.getLogger(__name__)
router       = APIRouter()
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "")
_key_header  = APIKeyHeader(name="X-Admin-Secret", auto_error=False)
_bearer = HTTPBearer(auto_error=False)


async def _verify_admin(
    key: str | None = Security(_key_header),
    admin_secret: Annotated[str | None, Header(alias="ADMIN_SECRET")] = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    if ADMIN_SECRET and any(
        value and secrets.compare_digest(value.encode(), ADMIN_SECRET.encode()) for value in (key, admin_secret)
    ):
        return "admin-secret"
    if credentials:
        claims = await verify_firebase_token(credentials.credentials)
        if claims:
            # Read the authoritative role on every request, so role revocation is immediate.
            snap = firestore.client().collection("users").document(claims["uid"]).get()
            if snap.exists and snap.to_dict().get("role") == "admin":
                return claims["uid"]
    raise HTTPException(status_code=403, detail="Admin access required.")


def _management_call(function, *args):
    try:
        return function(*args)
    except ManagementError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/admin/codes", response_model=PromoCodeRecord, status_code=201)
def create_code(payload: CreatePromoCode, actor: str = Depends(_verify_admin)):
    return _management_call(promos.create_code, payload, actor)


@router.get("/admin/codes", response_model=list[PromoCodeRecord])
def list_codes(_: str = Depends(_verify_admin)):
    return promos.list_codes()


@router.get("/admin/users", response_model=list[AdminUserRecord])
def list_users(_: str = Depends(_verify_admin)):
    return promos.list_users()


@router.patch("/admin/codes/{code}/revoke", response_model=PromoCodeRecord)
def revoke_code(code: str, actor: str = Depends(_verify_admin)):
    try:
        normalized = CodeInput(code=code).code
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid code format.")
    return _management_call(promos.revoke_code, normalized, actor)


@router.patch("/admin/users/{uid}/access", response_model=AdminUserRecord)
def update_access(uid: str, payload: UpdateUserAccess, actor: str = Depends(_verify_admin)):
    return _management_call(promos.update_access, uid, payload, actor)


@router.post("/admin/cleanup", response_model=CleanupResponse, summary="Trigger expired video cleanup")
async def cleanup(_: str = Security(_verify_admin)) -> CleanupResponse:
    logger.info("Admin: triggering cleanup")
    try:
        result = trigger_cleanup()
        return CleanupResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cleanup failed: {e}")


@router.get("/admin/stats", summary="System statistics")
async def stats(_: str = Security(_verify_admin)) -> dict:
    from firebase_admin import firestore as fs
    db = fs.client()
    total      = sum(1 for _ in db.collection("jobs").stream())
    completed  = sum(1 for _ in db.collection("jobs").where("status", "==", "completed").stream())
    processing = sum(1 for _ in db.collection("jobs").where("status", "==", "processing").stream())
    return {
        "total_jobs": total,
        "completed_jobs": completed,
        "processing_jobs": processing,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

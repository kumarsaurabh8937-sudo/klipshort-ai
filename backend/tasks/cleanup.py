"""Retention cleanup with per-object confirmation and retryable refund recovery."""
from __future__ import annotations
import logging
from datetime import datetime, timedelta, timezone
from tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


def utc(value):
    return value.replace(tzinfo=value.tzinfo or timezone.utc) if value else None


def trigger_cleanup() -> dict:
    from utils.firebase_auth import _init_firebase
    _init_firebase()
    from firebase_admin import firestore
    from google.cloud.firestore_v1.base_query import FieldFilter
    from services.r2_service import r2
    from services.credit_service import credits
    db = firestore.client()
    now = datetime.now(timezone.utc)
    errors, deleted, freed = [], 0, 0.
    # Pending refunds are idempotent against the original job-charge ledger.
    for doc in db.collection("jobs").where(filter=FieldFilter("refundPending", "==", True)).stream():
        try:
            data = doc.to_dict()
            if data.get("status") != "failed":
                continue
            credits.refund_credit(data["userId"], job_id=doc.id)
            doc.reference.update({"refundPending": False})
        except Exception:
            logger.exception("Refund recovery failed for %s", doc.id)
            errors.append(f"Job {doc.id}: refund recovery failed")
    candidates = {}
    for field, limit in (("expiresAt", now), ("createdAt", now - timedelta(days=7))):
        for doc in db.collection("jobs").where(filter=FieldFilter(field, "<=", limit)).stream():
            candidates[doc.id] = doc
    for doc in candidates.values():
        data = doc.to_dict()
        if data.get("status") == "expired":
            continue
        deadline = utc(data.get("expiresAt") or data.get("inputExpiresAt")
                       or (data["createdAt"] + timedelta(days=7)))
        if deadline > now:
            continue
        keys = {data.get("inputR2Key"), data.get("outputR2Key"), *data.get("pendingOutputKeys", [])}
        keys.update(c.get("r2_key") for c in data.get("clips", []))
        keys.discard(None)
        try:
            size = sum(r2.size_mb(key) for key in keys)
            # Never discard the manifest before storage confirms every deletion.
            if not all([r2.delete_object(key) for key in keys]):
                errors.append(f"Job {doc.id}: storage deletion incomplete; will retry")
                continue
            if data.get("status") in ("failed", "queued", "processing"):
                credits.refund_credit(data["userId"], job_id=doc.id)
            doc.reference.update({"status": "expired", "outputUrl": None, "download_url": None,
                                  "outputR2Key": None, "inputR2Key": None, "clips": [],
                                  "pendingOutputKeys": [], "expiredAt": now, "refundPending": False})
            deleted += 1
            freed += size
        except Exception:
            logger.exception("Cleanup failed for %s", doc.id)
            errors.append(f"Job {doc.id}: cleanup failed; will retry")
    return {"deleted_count": deleted, "freed_storage_mb": round(freed, 2), "errors": errors}


@celery_app.task(name="tasks.cleanup.cleanup_expired_videos")
def cleanup_expired_videos():
    return trigger_cleanup()


if __name__ == "__main__":
    print(trigger_cleanup())

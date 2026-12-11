"""Job status + credits routers."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, Query
from fastapi.responses import StreamingResponse
from botocore.exceptions import ClientError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from middleware.rate_limiter import limiter
from models.schemas import CaptionLanguage, CreditBalance, JobStatusEnum, JobStatusResponse
from services.credit_service import credits as credit_svc
from services.r2_service import r2
from utils.firebase_auth import verify_firebase_token

logger   = logging.getLogger(__name__)
router   = APIRouter()
security = HTTPBearer()


async def get_current_user(creds: Annotated[HTTPAuthorizationCredentials, Depends(security)]) -> dict:
    decoded = await verify_firebase_token(creds.credentials)
    if not decoded:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")
    return decoded


def _owned_job(job_id: str, uid: str) -> dict:
    from firebase_admin import firestore
    doc = firestore.client().collection("jobs").document(job_id).get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Video not found.")
    data = doc.to_dict()
    if data.get("userId") != uid:
        raise HTTPException(status_code=403, detail="Access denied.")
    expires = data.get("expiresAt")
    if expires and expires.replace(tzinfo=expires.tzinfo or timezone.utc) <= datetime.now(timezone.utc):
        data = {**data, "status": "expired"}
    return data


@router.get("/jobs/{job_id}", response_model=JobStatusResponse, summary="Get job status")
@limiter.limit("60/minute")
async def get_job_status(
    request: Request,
    response: Response,
    job_id: str,
    current_user: dict = Depends(get_current_user),
) -> JobStatusResponse:
    data = _owned_job(job_id, current_user["uid"])
    response.headers["Cache-Control"] = "private, no-store"

    output_url = None
    clips = []
    output_url_expires_at = None
    if data.get("status") == "completed" and data.get("clips"):
        for clip in data["clips"]:
            url = None
            try:
                url = r2.presigned_url(clip["r2_key"], expiry=3600)
            except Exception:
                logger.warning("Preview signing failed for %s clip %s", job_id, clip["index"])
            clips.append({**{k: clip[k] for k in ("index", "title", "hook_score", "duration", "captions_preview") if k in clip}, "download_url": url})
        output_url = clips[0]["download_url"]
        output_url_expires_at = datetime.now(timezone.utc) + timedelta(seconds=3600)
    elif data.get("status") == "completed" and data.get("outputR2Key"):
        try:
            output_url = r2.presigned_url(data["outputR2Key"], expiry=3600)
            output_url_expires_at = datetime.now(timezone.utc) + timedelta(seconds=3600)
        except Exception as e:
            logger.warning(f"Presigned URL failed for {job_id}: {e}")

    return JobStatusResponse(
        job_id=job_id,
        status=JobStatusEnum(data.get("status", "queued")),
        progress=data.get("progress", 0),
        step=data.get("step"),
        output_url=output_url,
        output_url_expires_at=output_url_expires_at,
        thumbnail_url=data.get("thumbnailUrl"),
        expires_at=data.get("expiresAt"),
        duration=data.get("duration"),
        clips=clips,
        current_clip=data.get("currentClip", 0),
        clip_count=data.get("clipCount", len(clips)),
        filename=data.get("filename", "video.mp4"),
        caption_language=CaptionLanguage(data.get("captionLanguage", "hinglish")),
        created_at=data["createdAt"],
        error_message=data.get("errorMessage"),
        stage_index=data.get("stageIndex", 0),
        retry_count=data.get("retryCount", 0),
        retry_at=data.get("retryAt"),
        refund_pending=data.get("refundPending", False),
    )


@router.get("/jobs/{job_id}/download", summary="Download a completed short", response_class=StreamingResponse)
@limiter.limit("20/minute")
def download_job(request: Request, job_id: str, current_user: dict = Depends(get_current_user),
                 clip_index: int = Query(default=1, ge=1, le=3)):
    data = _owned_job(job_id, current_user["uid"])
    if data.get("status") == "expired":
        raise HTTPException(status_code=410, detail="This video's retention period has ended.")
    if data.get("status") != "completed" or not data.get("outputR2Key"):
        raise HTTPException(status_code=409, detail="The video is not ready to download.")
    from services.r2_service import BUCKET, get_client
    key = data["outputR2Key"]
    if data.get("clips"):
        clip = next((c for c in data["clips"] if c["index"] == clip_index), None)
        if not clip:
            raise HTTPException(status_code=404, detail="Short not found.")
        key = clip["r2_key"]
    elif clip_index != 1:
        raise HTTPException(status_code=404, detail="Short not found.")
    try:
        stored = get_client().get_object(Bucket=BUCKET, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in ("NoSuchKey", "404"):
            raise HTTPException(status_code=410, detail="This video is no longer available.") from exc
        raise HTTPException(status_code=502, detail="Video storage is temporarily unavailable. Please retry.") from exc
    body = stored["Body"]

    def chunks():
        try:
            yield from body.iter_chunks(chunk_size=1024 * 1024)
        finally:
            body.close()

    filename = (data.get("filename") or "klipshort").replace("\\", "/").rsplit("/", 1)[-1]
    filename = filename.rsplit(".", 1)[0] + (f"-short-{clip_index}.mp4" if data.get("clips") else "-short.mp4")
    headers = {
        "Cache-Control": "private, no-store",
        "Content-Disposition": "attachment; filename=\"klipshort.mp4\"; filename*=UTF-8''" + quote(filename, safe=""),
    }
    if "ContentLength" in stored:
        headers["Content-Length"] = str(stored["ContentLength"])
    return StreamingResponse(chunks(), media_type="video/mp4", headers=headers)


@router.get("/users/me/credits", response_model=CreditBalance, summary="Get credit balance")
@limiter.limit("30/minute")
async def get_credits(
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> CreditBalance:
    try:
        bal = credit_svc.get_balance(current_user["uid"])
        return CreditBalance(**bal)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/jobs/{job_id}/retry", summary="Retry a failed job with a retained source")
@limiter.limit("5/minute")
def retry_job(request: Request, job_id: str, current_user: dict = Depends(get_current_user)):
    uid = current_user["uid"]
    data = _owned_job(job_id, uid)
    if data.get("status") != "failed":
        raise HTTPException(status_code=409, detail="Only failed jobs can be retried.")
    deadline = data.get("inputExpiresAt") or (data["createdAt"] + timedelta(days=7))
    if not data.get("inputR2Key") or deadline <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Source retention has ended. Please upload the video again.")
    from services.r2_service import BUCKET, get_client
    try:
        get_client().head_object(Bucket=BUCKET, Key=data["inputR2Key"])
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            raise HTTPException(status_code=410, detail="The source is no longer available. Upload it again.") from exc
        raise HTTPException(status_code=503, detail="Source storage is temporarily unavailable.") from exc
    try:
        balance = credit_svc.reserve_job(uid, job_id)
    except ValueError as exc:
        code = 402 if "credits" in str(exc).lower() else 409
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    try:
        from routers.upload import enqueue_job
        enqueue_job(job_id, uid, data["inputR2Key"], data.get("captionLanguage", "hinglish"))
    except Exception as exc:
        from tasks.process_video import _update_job
        try:
            _update_job(job_id, status="failed", step="Queue unavailable", refundPending=True,
                        errorMessage="Retry could not be queued. Please try again shortly.")
        finally:
            credit_svc.refund_credit(uid, job_id=job_id)
            _update_job(job_id, refundPending=False)
        raise HTTPException(status_code=503, detail="Queue unavailable. Your credit was refunded.") from exc
    return {"job_id": job_id, "status": "queued", "credits_remaining": balance}

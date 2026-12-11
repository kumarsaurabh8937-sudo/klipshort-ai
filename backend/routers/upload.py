"""Stream uploads to disk; validate before reserving a credit or enqueueing."""
import logging
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from middleware.rate_limiter import limiter
from models.schemas import CaptionLanguage, JobStatusEnum, UploadResponse
from services.anti_spam_service import anti_spam
from services.credit_service import credits as credit_svc
from services.media_service import validate_source, MediaValidationError
from services.r2_service import r2
from utils.firebase_auth import verify_firebase_token

logger = logging.getLogger(__name__)
router = APIRouter()
security = HTTPBearer()
MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
ALLOWED_CONTENT_TYPES = {"video/mp4", "video/quicktime", "video/x-msvideo", "video/webm"}
TMP_DIR = Path(os.getenv("TMP_DIR", str(Path(tempfile.gettempdir()) / "klipshort-ai")))


async def get_current_user(creds: Annotated[HTTPAuthorizationCredentials, Depends(security)]) -> dict:
    decoded = await verify_firebase_token(creds.credentials)
    if not decoded:
        raise HTTPException(status_code=401, detail="Invalid token.")
    return decoded


def save_upload(file: UploadFile, path: Path) -> int:
    """Runs in FastAPI's threadpool, never loading the full file into RAM."""
    size = 0
    with path.open("wb") as target:
        while chunk := file.file.read(UPLOAD_CHUNK_BYTES):
            size += len(chunk)
            if size > MAX_FILE_SIZE_BYTES:
                raise HTTPException(status_code=413, detail="File exceeds 2 GB limit.")
            target.write(chunk)
    if not size:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    return size


def enqueue_job(job_id: str, uid: str, key: str, language: str) -> None:
    from tasks.process_video import process_video_task
    process_video_task.apply_async(kwargs={"job_id": job_id, "uid": uid,
        "input_r2_key": key, "caption_language": language}, queue="video_processing")


@router.post("/upload", response_model=UploadResponse, status_code=201)
@limiter.limit("5/minute")
def upload_video(request: Request, file: UploadFile = File(...),
                 caption_language: CaptionLanguage = Form(CaptionLanguage.hinglish),
                 device_id: str = Form("unknown"), current_user: dict = Depends(get_current_user)):
    uid = current_user["uid"]
    ip = request.client.host if request.client else "unknown"
    ok, reason = anti_spam.check_and_register(uid, ip, device_id)
    if not ok:
        raise HTTPException(status_code=429, detail=reason)
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported file type. Use MP4, MOV, AVI or WebM.")
    try:
        if not credit_svc.has_credits(uid):
            raise HTTPException(status_code=402, detail="Insufficient credits. Please upgrade your plan.")
    except ValueError:
        credit_svc.initialize_user(uid, current_user.get("email"), current_user.get("name"))

    job_id = f"job_{uuid.uuid4().hex}"
    ext = {"video/mp4": ".mp4", "video/quicktime": ".mov",
           "video/x-msvideo": ".avi", "video/webm": ".webm"}[file.content_type]
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = TMP_DIR / f"{job_id}_input{ext}"
    key = f"inputs/{uid}/{job_id}{ext}"
    uploaded = reserved = accepted = False
    try:
        save_upload(file, tmp_path)
        try:
            media = validate_source(tmp_path)
        except MediaValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ok, reason = anti_spam.track_upload(uid, ip)
        if not ok:
            raise HTTPException(status_code=429, detail=reason)
        uploaded = True
        r2.upload_file(tmp_path, key, content_type=file.content_type)
        now = datetime.now(timezone.utc)
        job = {"jobId": job_id, "userId": uid, "status": "queued", "progress": 0,
               "stageIndex": 0, "step": "Queued for processing…", "filename": file.filename or "video.mp4",
               "captionLanguage": caption_language.value, "inputR2Key": key,
               "inputExpiresAt": now + timedelta(days=7), "sourceDuration": media["duration"],
               "outputR2Key": None, "outputUrl": None, "clips": [], "thumbnailUrl": None,
               "duration": None, "expiresAt": None, "createdAt": now, "updatedAt": now,
               "errorMessage": None, "retryCount": 0}
        try:
            remaining = credit_svc.reserve_job(uid, job_id, job)
            reserved = True
        except ValueError as exc:
            raise HTTPException(status_code=402, detail=str(exc)) from exc
        enqueue_job(job_id, uid, key, caption_language.value)
        accepted = True
        return UploadResponse(job_id=job_id, status=JobStatusEnum.queued,
                              credits_remaining=remaining,
                              estimated_duration=max(60, round(media["duration"] * 1.5)))
    except HTTPException:
        raise
    except Exception:
        logger.exception("[%s] Upload preparation failed", job_id)
        raise HTTPException(status_code=503, detail="Upload could not be queued. Please try again.")
    finally:
        tmp_path.unlink(missing_ok=True)
        if not accepted:
            if reserved:
                from firebase_admin import firestore
                refund_pending = True
                try:
                    credit_svc.refund_credit(uid, job_id=job_id)
                    refund_pending = False
                except Exception:
                    logger.exception("[%s] Queue failure refund needs recovery", job_id)
                try:
                    firestore.client().collection("jobs").document(job_id).update({
                        "status": "failed", "step": "Queue unavailable",
                        "errorMessage": "Queue unavailable. Upload the source again.",
                        "inputR2Key": None, "refundPending": refund_pending, "updatedAt": datetime.now(timezone.utc)})
                except Exception:
                    logger.exception("[%s] Unable to record queue failure", job_id)
            if uploaded and not r2.delete_object(key):
                logger.error("[%s] Source cleanup deferred to storage lifecycle", job_id)

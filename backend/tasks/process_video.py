"""Run transcription once, then render distinct clips through all nine stages."""
from __future__ import annotations
import logging
import os
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tasks.celery_app import celery_app

logger = logging.getLogger(__name__)
TMP_ROOT = Path(os.getenv("TMP_DIR", str(Path(tempfile.gettempdir()) / "klipshort-ai")))


def _update_job(job_id: str, **fields) -> None:
    from firebase_admin import firestore
    fields["updatedAt"] = datetime.now(timezone.utc)
    firestore.client().collection("jobs").document(job_id).update(fields)


@celery_app.task(bind=True, name="tasks.process_video.process_video_task", max_retries=2, default_retry_delay=30)
def process_video_task(self, job_id: str, uid: str, input_r2_key: str, caption_language: str = "hinglish") -> dict:
    tmp_dir = TMP_ROOT / job_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    uploaded_keys = []
    stage = "Preparing pipeline"
    r2 = None
    try:
        from utils.firebase_auth import _init_firebase
        _init_firebase()
        from services.r2_service import r2
        from services.credit_service import credits as credit_svc
        from services.watermark_service import watermark_service
        from services.media_service import validate_source, assert_av_sync
        stage = "Initializing media pipeline"
        _update_job(job_id, status="processing", progress=3, stageIndex=1, step=stage,
                    errorMessage=None, retryCount=self.request.retries, retryAt=None, clips=[])
        from ai.transcriber import transcribe
        from ai.hook_extractor import extract_hooks
        from ai.face_tracker import crop_to_vertical
        from ai.zoom_engine import apply_zoom
        from ai.caption_renderer import render_captions, clean_text
        from ai.music_balancer import balance_music

        stage = "Downloading and validating source"
        _update_job(job_id, status="processing", progress=5, stageIndex=1, step=stage,
                    errorMessage=None, retryCount=self.request.retries, retryAt=None, clips=[])
        source = tmp_dir / "input.mp4"
        r2.download_file(input_r2_key, source, progress=lambda message: _update_job(job_id, step=message))
        media = validate_source(source)
        stage = "Whisper transcription"
        _update_job(job_id, progress=15, stageIndex=2, step=stage)
        words = transcribe(source, language=caption_language,
                           on_progress=lambda message: _update_job(job_id, step=message))["words"]
        stage = "Viral hook extraction"
        _update_job(job_id, progress=25, stageIndex=3, step="Selecting distinct spoken hooks…")
        hooks = extract_hooks(words, total_duration=media["duration"], target=3)
        if not hooks:
            raise ValueError("No usable spoken segments were found.")
        balance = credit_svc.get_balance(uid)
        clips = []
        expires_at = None
        for index, hook in enumerate(hooks, 1):
            clip_dir = tmp_dir / f"clip_{index}"
            clip_dir.mkdir()
            hook_words = [w for w in words if hook.start <= w["start"] < hook.end]
            def report(number: int, message: str):
                nonlocal stage
                stage = f"Short {index}/{len(hooks)} — {message}"
                # Each clip traverses stages 4–9; overall progress never goes backwards.
                progress = round(30 + ((index - 1) + (number - 4) / 6) / len(hooks) * 65)
                _update_job(job_id, stageIndex=number, progress=progress, step=stage,
                            currentClip=index, clipCount=len(hooks))
            report(4, "Adaptive vertical framing")
            cropped = clip_dir / "cropped.mp4"
            layout = {}
            crop_to_vertical(source, cropped, hook.start, hook.end, layout_info=layout)
            report(5, "Keyword zoom")
            zoomed = clip_dir / "zoomed.mp4"
            apply_zoom(cropped, zoomed, hook_words, hook.start, preserve_edges=layout.get("chart_safe", False))
            report(6, "Word-by-word captions")
            captioned = clip_dir / "captioned.mp4"
            render_captions(zoomed, captioned, hook_words, hook.start)
            report(7, "Voice normalization and music ducking")
            mixed = clip_dir / "mixed.mp4"
            balance_music(captioned, mixed)
            report(8, "Watermark and final sync verification")
            final = clip_dir / f"short_{index}.mp4"
            if balance.get("watermark_free", balance["is_paid"]):
                shutil.copy2(mixed, final)  # An intentional paid-plan watermark skip.
            else:
                watermark_service.apply(mixed, final)
            info = assert_av_sync(final, expected_duration=hook.duration)
            if (info["width"], info["height"]) != (1080, 1920):
                raise RuntimeError("Final output is not 1080×1920.")
            report(9, "Uploading completed clip")
            key = f"outputs/{uid}/{job_id}/short_{index}.mp4"
            uploaded_keys.append(key)
            _update_job(job_id, pendingOutputKeys=uploaded_keys.copy())
            r2.upload_file(final, key, content_type="video/mp4")
            if expires_at is None:
                expires_at = datetime.now(timezone.utc) + timedelta(days=7)
            url = r2.presigned_url(key, expiry=3600)
            clips.append({"index": index, "title": clean_text(hook.text)[:90] or f"Short {index}",
                          "hook_score": hook.score, "duration": round(info["duration"], 3),
                          "download_url": url, "r2_key": key, "source_start": hook.start,
                          "source_end": hook.end, "layout": layout.get("layout", "face_follow"),
                          "captions_preview": clean_text(hook.text)[:240]})
        first = clips[0]
        _update_job(job_id, status="completed", progress=100, stageIndex=9, step="All shorts are ready!",
                    clips=clips, pendingOutputKeys=[], outputR2Key=first["r2_key"],
                    outputUrl=first["download_url"], download_url=first["download_url"],
                    duration=first["duration"], expiresAt=expires_at,
                    errorMessage=None, retryAt=None, currentClip=len(clips), clipCount=len(clips))
        return {"job_id": job_id, "status": "completed", "clip_count": len(clips)}
    except Exception as exc:
        logger.exception("[%s] %s failed", job_id, stage)
        for key in uploaded_keys:
            try:
                if not r2.delete_object(key):
                    logger.error("[%s] Partial output cleanup deferred: %s", job_id, key)
            except Exception:
                logger.exception("[%s] Partial output cleanup deferred", job_id)
        from services.media_service import MediaValidationError
        if self.request.retries < self.max_retries and not isinstance(exc, (MediaValidationError, ValueError)):
            _update_job(job_id, status="queued", progress=0, stageIndex=0,
                        step=f"{stage} failed. Retrying automatically ({self.request.retries+1}/{self.max_retries})…",
                        retryCount=self.request.retries + 1,
                        retryAt=datetime.now(timezone.utc) + timedelta(seconds=self.default_retry_delay),
                        errorMessage=None)
            raise self.retry(exc=exc)
        # Refund even if recording the failure encounters a separate Firestore outage.
        try:
            _update_job(job_id, status="failed", step=stage, errorMessage=f"{stage}: {str(exc)[:800]}",
                        retryAt=None, clips=[], outputUrl=None, outputR2Key=None, refundPending=True)
        finally:
            from services.credit_service import credits as credit_svc
            credit_svc.refund_credit(uid, job_id=job_id)
            _update_job(job_id, refundPending=False)
        raise
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

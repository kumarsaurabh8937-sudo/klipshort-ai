"""Opt-in real Firebase/R2/Celery verification using an isolated disposable account.

Requires a worker connected to local Redis database 13. Never run against a
customer queue. Generated credentials stay in ignored tmp/, never stdout.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["REDIS_URL"] = "redis://127.0.0.1:6380/13"
from config import load_environment
load_environment()
from utils.firebase_auth import _init_firebase
_init_firebase()
from firebase_admin import auth, firestore
from dotenv import dotenv_values
from fastapi.testclient import TestClient
import httpx
from main import app
from services.credit_service import credits
from services.r2_service import r2
from services.media_service import assert_av_sync
from routers.upload import enqueue_job

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
FIXTURE = ROOT / "tmp/live-verification/fixture.json"


def cleanup():
    if not FIXTURE.is_file():
        return
    state = json.loads(FIXTURE.read_text())
    uid = state["uid"]
    assert uid.startswith("ksverify_")
    db = firestore.client()
    for job_id in state.get("job_ids", []):
        ref = db.collection("jobs").document(job_id)
        doc = ref.get()
        if doc.exists:
            data = doc.to_dict()
            assert data["userId"] == uid
            keys = {data.get("inputR2Key"), data.get("outputR2Key"), *data.get("pendingOutputKeys", [])}
            keys.update(c.get("r2_key") for c in data.get("clips", []))
            keys.discard(None)
            for key in keys:
                assert f"/{uid}/" in key
                if not r2.delete_object(key):
                    raise RuntimeError("Test object cleanup failed")
            ref.delete()
    user_ref = db.collection("users").document(uid)
    for doc in user_ref.collection("credit_charges").stream():
        doc.reference.delete()
    user_ref.delete()
    key = state["ip"].replace(".", "_")
    for name in (f"ip_{key}", f"device_{state['device']}"):
        ref = db.collection("fingerprints").document(name)
        doc = ref.get()
        if doc.exists and doc.to_dict().get("uids") == [uid]:
            ref.delete()
    for day in state.get("days", []):
        db.collection("upload_attempts").document(f"{key}_{day}").delete()
    try:
        auth.delete_user(uid)
    except auth.UserNotFoundError:
        pass
    FIXTURE.unlink()
    print("Disposable cloud account, jobs and stored test objects removed.", flush=True)


def run(source: Path, keep: bool):
    if FIXTURE.exists():
        raise RuntimeError("Previous live fixture exists. Use --cleanup first.")
    uid = "ksverify_" + uuid.uuid4().hex[:20]
    password = secrets.token_urlsafe(24)
    email = uid + "@example.invalid"
    state = {"uid": uid, "email": email, "password": password, "job_ids": [],
             "ip": f"203.0.113.{secrets.randbelow(240)+10}", "device": uid,
             "days": [datetime.now(timezone.utc).strftime("%Y-%m-%d")]}
    def save():
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(state), encoding="utf-8")
    save()
    report = {"checks": [], "clips": []}
    def passed(label):
        report["checks"].append(label)
        print("PASS:", label, flush=True)
    try:
        auth.create_user(uid=uid, email=email, password=password)
        config = dotenv_values(ROOT / "frontend/.env.local")
        response = httpx.post("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
            params={"key": config["NEXT_PUBLIC_FIREBASE_API_KEY"]},
            json={"email": email, "password": password, "returnSecureToken": True}, timeout=30)
        if response.status_code != 200:
            raise RuntimeError(f"Firebase email login failed with status {response.status_code}")
        headers = {"Authorization": "Bearer " + response.json()["idToken"]}
        passed("Real Firebase email/password login")
        credits.initialize_user(uid, email, "Pipeline verification")
        db = firestore.client()
        client = TestClient(app, client=(state["ip"], 45678))
        # Real corrupt file from the reported incident, when available.
        original = Path(r"F:\trading course\Saeed shik course full wyckoff\0. about trading industry\0.about trading industry\1. Intro to forex trading.mp4.crdownload.mp4")
        if not original.is_file():
            original = FIXTURE.parent / "truncated.mp4"
            raw = source.read_bytes()
            original.write_bytes(raw[:len(raw)//2])
        with original.open("rb") as handle:
            rejected = client.post("/api/v1/upload", headers=headers,
                files={"file": ("incomplete.mp4", handle, "video/mp4")}, data={"device_id": uid})
        assert rejected.status_code == 400, (rejected.status_code, rejected.text)
        assert credits.get_balance(uid)["credits"] == 3
        passed("Reported corrupt source rejected HTTP 400 without charging")
        with source.open("rb") as handle:
            uploaded = client.post("/api/v1/upload", headers=headers,
                files={"file": ("Live pipeline verification.mp4", handle, "video/mp4")},
                data={"device_id": uid, "caption_language": "english"})
        assert uploaded.status_code == 201, (uploaded.status_code, uploaded.text)
        job_id = uploaded.json()["job_id"]
        state["job_ids"].append(job_id); save()
        assert credits.get_balance(uid)["credits"] == 2
        passed("Validated upload stored, job/charge reserved atomically, Celery queued")
        def wait(job_id):
            previous = None
            for _ in range(300):
                response = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
                assert response.status_code == 200, response.status_code
                job = response.json()
                marker = (job["status"], job["step"])
                if marker != previous:
                    print("Stage:", job["status"], job["progress"], job["step"], flush=True)
                    previous = marker
                if job["status"] in ("completed", "failed", "expired") and not job.get("refund_pending"):
                    return job
                time.sleep(3)
            raise TimeoutError("Live pipeline did not finish within 15 minutes")
        completed = wait(job_id)
        assert completed["status"] == "completed", completed.get("error_message")
        assert len(completed["clips"]) == 3
        passed("Real Whisper, MediaPipe and all rendering stages produced 3 clips")
        for clip in completed["clips"]:
            download = client.get(f"/api/v1/jobs/{job_id}/download", params={"clip_index": clip["index"]}, headers=headers)
            assert download.status_code == 200
            output = FIXTURE.parent / f"short_{clip['index']}.mp4"
            output.write_bytes(download.content)
            info = assert_av_sync(output, expected_duration=clip["duration"])
            assert (info["width"], info["height"]) == (1080, 1920)
            report["clips"].append({"index": clip["index"], **info})
        passed("All 3 authenticated downloads decode at 1080x1920 and A/V delta <= 0.15s")
        denied = client.get(f"/api/v1/jobs/{job_id}/download")
        assert denied.status_code == 401
        passed("Unauthenticated download blocked")
        failed_id = "job_" + uuid.uuid4().hex
        bad = FIXTURE.parent / "bad-worker-source.mp4"
        bad.write_bytes(b"This is deliberately invalid test media")
        key = f"inputs/{uid}/{failed_id}.mp4"
        r2.upload_file(bad, key)
        now = datetime.now(timezone.utc)
        credits.reserve_job(uid, failed_id, {"jobId": failed_id, "userId": uid, "status": "queued",
            "progress": 0, "createdAt": now, "inputExpiresAt": now+timedelta(days=7),
            "inputR2Key": key, "filename": "Invalid test media.mp4", "captionLanguage": "english"})
        state["job_ids"].append(failed_id); save()
        enqueue_job(failed_id, uid, key, "english")
        assert wait(failed_id)["status"] == "failed"
        assert credits.get_balance(uid)["credits"] == 2
        credits.refund_credit(uid, job_id=failed_id)
        assert credits.get_balance(uid)["credits"] == 2
        passed("Real terminal worker failure refunds exactly one credit")
        retry = client.post(f"/api/v1/jobs/{failed_id}/retry", headers=headers)
        assert retry.status_code == 200, retry.text
        assert wait(failed_id)["status"] == "failed"
        assert credits.get_balance(uid)["credits"] == 2
        passed("Real retry endpoint requeues retained source and refunds failed retry")
        report["status"] = "passed"
        (FIXTURE.parent / "report.json").write_text(json.dumps(report, indent=2))
        print("Live verification passed:", len(report["checks"]), "checks.", flush=True)
    finally:
        if not keep:
            cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--source", type=Path, default=ROOT / "tmp/live-verification/source.mp4")
    parser.add_argument("--keep-for-browser", action="store_true")
    parser.add_argument("--cleanup", action="store_true")
    args = parser.parse_args()
    if args.cleanup:
        cleanup()
    elif args.live:
        run(args.source, args.keep_for_browser)
    else:
        parser.error("Use --live to opt into cloud-backed verification, or --cleanup")

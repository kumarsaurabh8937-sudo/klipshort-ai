from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from main import app
from routers import upload, jobs
from services.media_service import MediaValidationError
from services.credit_service import CreditService
from test_admin_codes import Database, transactional


class AtomicJobCreditTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db.data[("users", "user")] = {"credits": 3}
        self.addCleanup(patch.stopall)
        patch("firebase_admin.firestore.client", return_value=self.db).start()
        patch("firebase_admin.firestore.transactional", side_effect=transactional).start()

    def test_job_and_charge_are_created_together(self):
        self.assertEqual(CreditService.reserve_job("user", "job", {"status": "queued", "userId": "user"}), 2)
        self.assertEqual(self.db.data[("jobs", "job")]["status"], "queued")
        self.assertEqual(self.db.data[("users", "user", "credit_charges", "job")]["amount"], 1)
        with self.assertRaises(ValueError):
            CreditService.reserve_job("user", "job", {"status": "queued"})
        self.assertEqual(self.db.data[("users", "user")]["credits"], 2)

    def test_insufficient_credit_never_creates_job_or_ledger(self):
        self.db.data[("users", "user")]["credits"] = 0
        with self.assertRaisesRegex(ValueError, "credits"):
            CreditService.reserve_job("user", "job", {"status": "queued"})
        self.assertNotIn(("jobs", "job"), self.db.data)
        self.assertNotIn(("users", "user", "credit_charges", "job"), self.db.data)

    def test_refund_is_once_and_unrecorded_charge_cannot_mint_credit(self):
        CreditService.refund_credit("user", "missing")
        self.assertEqual(self.db.data[("users", "user")]["credits"], 3)
        CreditService.reserve_job("user", "job", {"status": "failed", "userId": "user"})
        for _ in range(3):
            CreditService.refund_credit("user", "job")
        self.assertEqual(self.db.data[("users", "user")]["credits"], 3)

    def test_concurrent_retries_reserve_one_credit_and_one_job_attempt(self):
        CreditService.reserve_job("user", "job", {"status": "failed", "userId": "user"})
        CreditService.refund_credit("user", "job")
        def retry(_):
            try:
                return CreditService.reserve_job("user", "job")
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(retry, range(8)))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(self.db.data[("users", "user")]["credits"], 2)

    def test_unlimited_jobs_do_not_charge_or_refund(self):
        self.db.data[("users", "user")]["role"] = "admin"
        CreditService.reserve_job("user", "job", {"status": "failed", "userId": "user"})
        CreditService.refund_credit("user", "job")
        CreditService.reserve_job("user", "job")
        self.assertEqual(self.db.data[("users", "user")]["credits"], 3)

    def test_retry_cannot_race_an_in_progress_failure_refund(self):
        CreditService.reserve_job("user", "job", {"status": "failed", "userId": "user", "refundPending": True})
        with self.assertRaisesRegex(ValueError, "finalized"):
            CreditService.reserve_job("user", "job")
        self.assertEqual(self.db.data[("users", "user")]["credits"], 2)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(upload, "TMP_DIR", Path(self.directory.name)).start()
        patch.object(upload.limiter, "enabled", False).start()
        self.credit = patch.object(upload, "credit_svc").start()
        self.credit.has_credits.return_value = True
        self.credit.reserve_job.return_value = 2
        self.storage = patch.object(upload, "r2").start()
        patch.object(upload.anti_spam, "check_and_register", return_value=(True, "")).start()
        self.track = patch.object(upload.anti_spam, "track_upload", return_value=(True, "")).start()
        self.validate = patch.object(upload, "validate_source", return_value={"duration": 120}).start()
        self.enqueue = patch.object(upload, "enqueue_job").start()
        self.database = patch("firebase_admin.firestore.client").start().return_value
        app.dependency_overrides[upload.get_current_user] = lambda: {"uid": "owner"}
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)

    def send(self):
        return self.client.post("/api/v1/upload", files={"file": ("video.mp4", b"testbytes", "video/mp4")})

    def test_corrupt_upload_is_400_before_storage_and_charge(self):
        self.validate.side_effect = MediaValidationError("incomplete source")
        response = self.send()
        self.assertEqual(response.status_code, 400)
        self.credit.reserve_job.assert_not_called()
        self.storage.upload_file.assert_not_called()
        self.track.assert_not_called()
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_stream_reads_are_bounded_and_size_limit_cleans_up(self):
        class BoundedRead(BytesIO):
            def read(self, size=-1):
                if size != upload.UPLOAD_CHUNK_BYTES:
                    raise AssertionError("Whole-file RAM read is forbidden")
                return super().read(size)
        source = UploadFile(BoundedRead(b"x" * (upload.UPLOAD_CHUNK_BYTES + 5)))
        path = Path(self.directory.name) / "stream.mp4"
        self.assertEqual(upload.save_upload(source, path), upload.UPLOAD_CHUNK_BYTES + 5)
        with patch.object(upload, "MAX_FILE_SIZE_BYTES", 4):
            source.file.seek(0)
            with self.assertRaises(HTTPException) as exc:
                upload.save_upload(source, path)
            self.assertEqual(exc.exception.status_code, 413)

    def test_firestore_failure_never_enqueues_and_deletes_source(self):
        self.credit.reserve_job.side_effect = RuntimeError("Firestore unavailable")
        self.assertEqual(self.send().status_code, 503)
        self.enqueue.assert_not_called()
        self.storage.delete_object.assert_called_once()
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_enqueue_failure_marks_failed_refunds_and_deletes_source(self):
        self.enqueue.side_effect = RuntimeError("broker unavailable")
        self.assertEqual(self.send().status_code, 503)
        self.credit.refund_credit.assert_called_once()
        self.storage.delete_object.assert_called_once()
        failed = self.database.collection.return_value.document.return_value.update.call_args.args[0]
        self.assertEqual(failed["status"], "failed")
        self.assertIsNone(failed["inputR2Key"])

    def test_valid_upload_reserves_once_and_enqueues_after_validation(self):
        self.assertEqual(self.send().status_code, 201)
        self.credit.reserve_job.assert_called_once()
        self.enqueue.assert_called_once()
        self.storage.delete_object.assert_not_called()


class RetryRouteTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(jobs.limiter, "enabled", False).start()
        app.dependency_overrides[jobs.get_current_user] = lambda: {"uid": "owner"}
        self.addCleanup(app.dependency_overrides.clear)
        self.data = {"status": "failed", "userId": "owner", "inputR2Key": "inputs/owner/job.mp4",
                     "createdAt": datetime.now(timezone.utc), "captionLanguage": "hindi"}
        self.owned = patch.object(jobs, "_owned_job", side_effect=lambda *args: dict(self.data)).start()
        self.client = TestClient(app)
        self.credit = patch.object(jobs, "credit_svc").start()
        self.credit.reserve_job.return_value = 2
        self.storage = patch("services.r2_service.get_client").start().return_value
        self.enqueue = patch("routers.upload.enqueue_job").start()

    def test_retry_existing_source_queues_once(self):
        response = self.client.post("/api/v1/jobs/job/retry")
        self.assertEqual(response.status_code, 200)
        self.credit.reserve_job.assert_called_once_with("owner", "job")
        self.enqueue.assert_called_once_with("job", "owner", "inputs/owner/job.mp4", "hindi")

    def test_retention_or_state_rejected_before_credit(self):
        self.data["status"] = "completed"
        self.assertEqual(self.client.post("/api/v1/jobs/job/retry").status_code, 409)
        self.data["status"] = "failed"
        self.data["createdAt"] -= timedelta(days=8)
        self.assertEqual(self.client.post("/api/v1/jobs/job/retry").status_code, 410)
        self.credit.reserve_job.assert_not_called()

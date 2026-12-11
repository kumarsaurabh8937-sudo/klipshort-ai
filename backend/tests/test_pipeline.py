"""Processing state, retry and credit invariants without cloud calls or model loads."""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from celery.exceptions import Retry
from fastapi.testclient import TestClient

from main import app
from tasks import process_video
from tasks.celery_app import initialize_worker_firebase


class PipelineTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(process_video, "TMP_ROOT", Path(directory.name)).start()
        self.update = patch.object(process_video, "_update_job").start()
        patch("utils.firebase_auth._init_firebase").start()
        self.credit = MagicMock()
        self.credit.get_balance.return_value = {"is_paid": False}
        self.transcribe = MagicMock(return_value={"words": [{"word": "hello", "start": 0, "end": 1}]})
        self.storage = MagicMock()
        self.storage.presigned_url.return_value = "https://example.com/video"
        self.watermark = MagicMock()
        self.hooks = [SimpleNamespace(start=i*15, end=(i+1)*15, duration=15, score=75-i,
                                      text=f"Hook {i+1}") for i in range(3)]
        patch("services.media_service.validate_source", return_value={"duration": 60}).start()
        patch("services.media_service.assert_av_sync", return_value={"duration": 15, "width": 1080, "height": 1920}).start()
        modules = {
            "services.r2_service": MagicMock(r2=self.storage, BUCKET="test-bucket"),
            "services.credit_service": MagicMock(credits=self.credit),
            "services.watermark_service": MagicMock(watermark_service=self.watermark),
            "ai.transcriber": MagicMock(transcribe=self.transcribe),
            "ai.hook_extractor": MagicMock(extract_hooks=MagicMock(return_value=self.hooks)),
            "ai.face_tracker": MagicMock(), "ai.zoom_engine": MagicMock(),
            "ai.caption_renderer": MagicMock(clean_text=lambda value: value.strip()), "ai.music_balancer": MagicMock(),
        }
        patch.dict("sys.modules", modules).start()
        patch.object(process_video.shutil, "copy2").start()
        self.task = process_video.process_video_task

    def run_task(self, retries=0):
        self.task.push_request(retries=retries)
        try:
            return self.task.run("job", "user", "inputs/test.mp4")
        finally:
            self.task.pop_request()

    def test_reports_all_nine_stages_and_completion(self):
        self.assertEqual(self.run_task()["status"], "completed")
        stages = [call.kwargs["stageIndex"] for call in self.update.call_args_list if "stageIndex" in call.kwargs]
        self.assertEqual(stages, [1, 1, 2, 3] + [4, 5, 6, 7, 8, 9] * 3 + [9])
        self.assertEqual(self.update.call_args.kwargs["progress"], 100)
        self.assertIsNone(self.update.call_args.kwargs["errorMessage"])
        self.credit.refund_credit.assert_not_called()
        self.assertEqual(self.watermark.apply.call_count, 3)
        clips = self.update.call_args.kwargs["clips"]
        self.assertEqual([clip["index"] for clip in clips], [1, 2, 3])
        self.assertEqual(len({clip["r2_key"] for clip in clips}), 3)
        self.assertEqual(self.update.call_args.kwargs["outputR2Key"], clips[0]["r2_key"])
        progress = [call.kwargs["progress"] for call in self.update.call_args_list if "progress" in call.kwargs]
        self.assertEqual(progress, sorted(progress))

    def test_paid_watermark_skip_still_reports_stage_eight(self):
        self.credit.get_balance.return_value = {"is_paid": True}
        self.run_task()
        self.watermark.apply.assert_not_called()
        self.assertTrue(any(call.kwargs.get("stageIndex") == 8 for call in self.update.call_args_list))

    def test_intermediate_failure_stays_queued_and_never_refunds(self):
        self.transcribe.side_effect = RuntimeError("test failure")
        for attempt in (0, 1):
            with self.subTest(attempt=attempt), patch.object(self.task, "retry", side_effect=Retry()) as retry:
                with self.assertRaises(Retry):
                    self.run_task(attempt)
                retry.assert_called_once()
                state = self.update.call_args.kwargs
                self.assertEqual(state["status"], "queued")
                self.assertEqual(state["retryCount"], attempt + 1)
                self.assertEqual(state["stageIndex"], 0)
                self.assertIsNone(state["errorMessage"])
                self.assertIsNotNone(state["retryAt"])
                self.credit.refund_credit.assert_not_called()

    def test_final_failure_refunds_actual_job_charge(self):
        self.transcribe.side_effect = RuntimeError("test failure")
        with patch.object(self.task, "retry") as retry:
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                self.run_task(2)
            retry.assert_not_called()
        failed = next(c.kwargs for c in self.update.call_args_list if c.kwargs.get("status") == "failed")
        self.assertIn("Whisper transcription: test failure", failed["errorMessage"])
        self.credit.refund_credit.assert_called_once_with("user", job_id="job")

    def test_partial_outputs_deleted_on_later_clip_failure(self):
        self.storage.upload_file.side_effect = [None, RuntimeError("storage unavailable")]
        with self.assertRaisesRegex(RuntimeError, "storage unavailable"):
            self.run_task(2)
        keys = [call.args[0] for call in self.storage.delete_object.call_args_list]
        self.assertEqual(keys, ["outputs/user/job/short_1.mp4", "outputs/user/job/short_2.mp4"])
        self.credit.refund_credit.assert_called_once_with("user", job_id="job")

    def test_invalid_source_fails_without_retries_and_refunds(self):
        from services.media_service import MediaValidationError
        with patch("services.media_service.validate_source", side_effect=MediaValidationError("corrupt")):
            with self.assertRaisesRegex(MediaValidationError, "corrupt"):
                self.run_task()
        self.transcribe.assert_not_called()
        self.credit.refund_credit.assert_called_once_with("user", job_id="job")

    def test_worker_startup_initializes_firebase(self):
        with patch("utils.firebase_auth._init_firebase") as initialize:
            initialize_worker_firebase()
        initialize.assert_called_once()

    def test_status_api_exposes_stage_and_retry_metadata(self):
        database = MagicMock()
        database.collection.return_value.document.return_value.get.return_value.to_dict.return_value = {
            "userId": "owner", "status": "queued", "progress": 0, "stageIndex": 0,
            "retryCount": 1, "retryAt": datetime.now(timezone.utc),
            "step": "Retrying automatically", "createdAt": datetime.now(timezone.utc),
        }
        with patch("firebase_admin.firestore.client", return_value=database), patch(
            "routers.jobs.verify_firebase_token", new=AsyncMock(return_value={"uid": "owner"})
        ):
            response = TestClient(app).get("/api/v1/jobs/job", headers={"Authorization": "Bearer test"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["retry_count"], 1)
        self.assertEqual(response.json()["stage_index"], 0)
        self.assertIsNotNone(response.json()["retry_at"])

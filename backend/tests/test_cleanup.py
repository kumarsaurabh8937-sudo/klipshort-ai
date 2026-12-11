from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from tasks.cleanup import trigger_cleanup


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch("utils.firebase_auth._init_firebase").start()
        self.storage = patch("services.r2_service.r2").start()
        self.storage.delete_object.return_value = True
        self.storage.size_mb.return_value = 1
        self.credit = patch("services.credit_service.credits").start()
        self.data = {"status": "completed", "userId": "owner", "createdAt": datetime.now(timezone.utc)-timedelta(days=8),
            "expiresAt": datetime.now(timezone.utc)-timedelta(seconds=1), "inputR2Key": "inputs/source",
            "outputR2Key": "outputs/first", "clips": [{"r2_key": "outputs/first"}, {"r2_key": "outputs/second"}],
            "pendingOutputKeys": ["outputs/partial"]}
        self.doc = SimpleNamespace(id="job", to_dict=lambda: dict(self.data), reference=MagicMock())
        db = patch("firebase_admin.firestore.client").start().return_value
        db.collection.return_value.where.side_effect = lambda **kw: SimpleNamespace(stream=lambda: [self.doc]
            if kw["filter"].field_path != "refundPending" or self.data.get("refundPending") else [])

    def test_deletes_all_clip_and_partial_keys_before_expiring_metadata(self):
        result = trigger_cleanup()
        self.assertEqual(result["deleted_count"], 1)
        self.assertEqual(result["freed_storage_mb"], 4)
        self.assertEqual({c.args[0] for c in self.storage.delete_object.call_args_list},
                         {"inputs/source", "outputs/first", "outputs/second", "outputs/partial"})
        self.assertEqual(self.doc.reference.update.call_args.args[0]["clips"], [])

    def test_storage_error_keeps_manifest_for_recovery(self):
        self.storage.delete_object.return_value = False
        result = trigger_cleanup()
        self.assertEqual(result["deleted_count"], 0)
        self.assertTrue(result["errors"])
        self.doc.reference.update.assert_not_called()

    def test_completion_retention_is_not_shortened_by_old_upload_date(self):
        self.data["expiresAt"] = datetime.now(timezone.utc)+timedelta(days=1)
        self.assertEqual(trigger_cleanup()["deleted_count"], 0)
        self.storage.delete_object.assert_not_called()

    def test_pending_failure_refund_is_recovered(self):
        self.data.update(status="failed", refundPending=True, expiresAt=datetime.now(timezone.utc)+timedelta(days=1))
        trigger_cleanup()
        self.credit.refund_credit.assert_called_once_with("owner", job_id="job")
        self.doc.reference.update.assert_called_once_with({"refundPending": False})

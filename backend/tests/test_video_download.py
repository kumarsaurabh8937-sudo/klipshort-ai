"""Video retention, fresh preview links and authenticated binary downloads."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from botocore.response import StreamingBody
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from main import app


class VideoDownloadTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        self.data = {
            'userId': 'owner', 'status': 'completed', 'progress': 100,
            'outputR2Key': 'outputs/owner/job.mp4', 'outputUrl': 'https://example.com/expired',
            'createdAt': datetime.now(timezone.utc),
            'expiresAt': datetime.now(timezone.utc) + timedelta(days=7),
            'filename': 'my lesson.mp4',
        }
        self.document = MagicMock()
        self.document.exists = True
        self.document.to_dict.side_effect = lambda: self.data.copy()
        database = MagicMock()
        database.collection.return_value.document.return_value.get.return_value = self.document
        patch('firebase_admin.firestore.client', return_value=database).start()
        patch('routers.jobs.verify_firebase_token', new=AsyncMock(return_value={'uid': 'owner'})).start()
        self.storage = patch('services.r2_service.get_client').start().return_value
        self.client = TestClient(app)
        self.headers = {'Authorization': 'Bearer test'}

    def test_status_generates_fresh_link_and_never_caches_stored_url(self):
        with patch('routers.jobs.r2.presigned_url', side_effect=['https://example.com/fresh1', 'https://example.com/fresh2']):
            first = self.client.get('/api/v1/jobs/job', headers=self.headers)
            second = self.client.get('/api/v1/jobs/job', headers=self.headers)
        self.assertEqual(first.json()['output_url'], 'https://example.com/fresh1')
        self.assertEqual(second.json()['output_url'], 'https://example.com/fresh2')
        self.assertIn('no-store', second.headers['cache-control'])
        self.assertIsNotNone(second.json()['output_url_expires_at'])

    def test_download_streams_mp4_and_closes_storage_body(self):
        payload = b'\x00\x00\x00\x18ftypmp42-test-video'
        body = StreamingBody(BytesIO(payload), len(payload))
        with patch.object(body, 'close', wraps=body.close) as close:
            self.storage.get_object.return_value = {'Body': body, 'ContentLength': len(payload)}
            response = self.client.get('/api/v1/jobs/job/download', headers=self.headers)
            close.assert_called_once()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, payload)
        self.assertEqual(response.headers['content-type'], 'video/mp4')
        self.assertIn('attachment', response.headers['content-disposition'])
        self.assertIn('my%20lesson-short.mp4', response.headers['content-disposition'])
        self.assertIn('no-store', response.headers['cache-control'])

    def test_requires_auth_and_rejects_another_users_download(self):
        self.assertEqual(self.client.get('/api/v1/jobs/job/download').status_code, 401)
        self.data['userId'] = 'someone-else'
        self.assertEqual(self.client.get('/api/v1/jobs/job/download', headers=self.headers).status_code, 403)
        self.storage.get_object.assert_not_called()

    def test_missing_job_is_not_downloadable(self):
        self.document.exists = False
        self.assertEqual(self.client.get('/api/v1/jobs/job/download', headers=self.headers).status_code, 404)
        self.storage.get_object.assert_not_called()

    def test_expired_retention_is_enforced_before_cleanup(self):
        self.data['expiresAt'] = datetime.now(timezone.utc) - timedelta(seconds=1)
        with patch('routers.jobs.r2.presigned_url') as sign:
            status = self.client.get('/api/v1/jobs/job', headers=self.headers)
            self.assertEqual(status.json()['status'], 'expired')
            self.assertIsNone(status.json()['output_url'])
            sign.assert_not_called()
        self.assertEqual(self.client.get('/api/v1/jobs/job/download', headers=self.headers).status_code, 410)
        self.storage.get_object.assert_not_called()

    def test_unfinished_or_removed_output_is_not_downloaded(self):
        self.data['status'] = 'processing'
        self.assertEqual(self.client.get('/api/v1/jobs/job/download', headers=self.headers).status_code, 409)
        self.data['status'] = 'completed'
        self.storage.get_object.side_effect = ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
        self.assertEqual(self.client.get('/api/v1/jobs/job/download', headers=self.headers).status_code, 410)

    def test_multi_clip_status_renews_every_link_without_storage_keys(self):
        self.data['clips'] = [{'index': i, 'title': f'Hook {i}', 'hook_score': 80-i,
            'duration': 15., 'r2_key': f'outputs/clip{i}', 'download_url': 'https://example.com/stale',
            'captions_preview': 'A useful insight'} for i in range(1,4)]
        with patch('routers.jobs.r2.presigned_url', side_effect=lambda key, expiry: 'https://example.com/fresh/'+key):
            result = self.client.get('/api/v1/jobs/job', headers=self.headers).json()
        self.assertEqual(len(result['clips']), 3)
        self.assertEqual(result['output_url'], result['clips'][0]['download_url'])
        self.assertNotIn('r2_key', result['clips'][0])
        self.assertTrue(all('stale' not in c['download_url'] for c in result['clips']))

    def test_clip_index_controls_authenticated_object_and_rejects_missing_clip(self):
        self.data['clips'] = [{'index': 1, 'r2_key': 'outputs/first'}, {'index': 2, 'r2_key': 'outputs/second'}]
        body = StreamingBody(BytesIO(b'test'), 4)
        self.storage.get_object.return_value = {'Body': body, 'ContentLength': 4}
        result = self.client.get('/api/v1/jobs/job/download?clip_index=2', headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.storage.get_object.call_args.kwargs['Key'], 'outputs/second')
        self.assertIn('short-2.mp4', result.headers['content-disposition'])
        self.assertEqual(self.client.get('/api/v1/jobs/job/download?clip_index=3', headers=self.headers).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/jobs/job/download?clip_index=0', headers=self.headers).status_code, 422)

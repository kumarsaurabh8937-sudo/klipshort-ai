"""Whisper model download correctness without network or model loading."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from ai.model_cache import cached_model


class ModelCacheTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        self.payload = b'verified-model-weights'
        digest = hashlib.sha256(self.payload).hexdigest()
        self.url = f'https://example.com/{digest}/base.pt'

    def client(self, handler):
        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_download_validates_checksum_and_reports_progress(self):
        client = self.client(lambda request: httpx.Response(200, content=self.payload))
        messages = []
        with patch('ai.model_cache.httpx.Client', return_value=client):
            path = cached_model(self.url, self.cache, messages.append)
        self.assertEqual(path.read_bytes(), self.payload)
        self.assertFalse(path.with_suffix('.pt.part').exists())
        self.assertTrue(any('Downloading speech model:' in message for message in messages))

    def test_verified_cache_does_not_request_network(self):
        (self.cache / 'base.pt').write_bytes(self.payload)
        with patch('ai.model_cache.httpx.Client', side_effect=AssertionError('Unexpected download')):
            self.assertEqual(cached_model(self.url, self.cache).read_bytes(), self.payload)

    def test_partial_download_resumes_at_exact_offset(self):
        (self.cache / 'base.pt.part').write_bytes(self.payload[:5])
        def handler(request):
            self.assertEqual(request.headers['Range'], 'bytes=5-')
            return httpx.Response(206, content=self.payload[5:],
                                  headers={'Content-Range': f'bytes 5-{len(self.payload)-1}/{len(self.payload)}'})
        with patch('ai.model_cache.httpx.Client', return_value=self.client(handler)):
            self.assertEqual(cached_model(self.url, self.cache).read_bytes(), self.payload)

    def test_corrupt_download_is_not_promoted(self):
        # Capture the original client before patching the module reference.
        original_client = httpx.Client
        def factory(**kwargs):
            return original_client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b'corrupt')))
        with patch('ai.model_cache.httpx.Client', side_effect=factory):
            with self.assertRaisesRegex(RuntimeError, 'could not finish'):
                cached_model(self.url, self.cache)
        self.assertFalse((self.cache / 'base.pt').exists())

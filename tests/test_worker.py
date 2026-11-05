import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import numpy as np
import tifffile
from fastapi.testclient import TestClient

from starfield.worker import create_app
from starfield.remote import RemoteStack


TOKEN = 'test-token-only-not-a-real-secret-123456'


def sample_bytes():
    y, x = np.mgrid[:128, :128]
    a = np.full((128, 128), .02, dtype=np.float32)
    for sx, sy in [(20, 30), (50, 45), (100, 25), (85, 90), (30, 105)]:
        a += .7*np.exp(-((x-sx)**2+(y-sy)**2)/4).astype(np.float32)
    import io
    output = io.BytesIO()
    tifffile.imwrite(output, a)
    return output.getvalue()


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(token=TOKEN, data_dir=Path(self.tmp.name), max_side=128, backend='cpu')
        self.client = TestClient(self.app)
        self.headers = {'Authorization': 'Bearer '+TOKEN, 'X-Filename': 'test.tiff'}

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def test_authentication_and_no_path_traversal(self):
        self.assertEqual(self.client.get('/v1/health').status_code, 401)
        self.assertEqual(self.client.post('/v1/process?stream=../other', headers=self.headers,
                                          content=sample_bytes()).status_code, 422)
        bad = {**self.headers, 'X-Filename': '../secret.tiff'}
        self.assertEqual(self.client.post('/v1/process?stream=phone', headers=bad,
                                          content=sample_bytes()).status_code, 422)

    def test_duplicate_retry_and_independent_streams(self):
        body = sample_bytes()
        result = self.client.post('/v1/process?stream=phone', headers=self.headers, content=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()['accepted'], result.text)
        self.assertEqual(result.json()['count'], 1)
        duplicate = self.client.post('/v1/process?stream=phone', headers=self.headers, content=body)
        self.assertEqual(duplicate.json()['count'], 1)
        self.assertTrue(duplicate.json()['duplicate'])
        camera = self.client.post('/v1/process?stream=canon', headers=self.headers, content=body)
        self.assertEqual(camera.json()['count'], 1)
        download = self.client.get('/v1/streams/phone/linear', headers=self.headers)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.headers['content-type'], 'image/tiff')
        self.assertNotIn(self.tmp.name, result.text)

    def test_restart_replays_preserved_originals_without_double_counting(self):
        body = sample_bytes()
        first = self.client.post('/v1/process?stream=phone', headers=self.headers, content=body)
        self.assertTrue(first.json()['accepted'])
        other = TestClient(create_app(token=TOKEN, data_dir=Path(self.tmp.name), max_side=128, backend='cpu'))
        response = other.post('/v1/process?stream=phone', headers=self.headers, content=body)
        self.assertEqual(response.json()['count'], 1)
        self.assertTrue(response.json()['duplicate'])
        other.close()

    def test_corrupt_frame_does_not_create_stack_and_checksum_checked(self):
        response = self.client.post('/v1/process?stream=bad', headers=self.headers, content=b'not tiff')
        self.assertFalse(response.json()['accepted'])
        wrong = {**self.headers, 'X-Content-SHA256': '0'*64}
        self.assertEqual(self.client.post('/v1/process?stream=phone', headers=wrong,
                                          content=sample_bytes()).status_code, 422)

    def test_upload_limit(self):
        app = create_app(token=TOKEN, data_dir=Path(self.tmp.name)/'limited', max_upload_bytes=8)
        with TestClient(app) as client:
            self.assertEqual(client.post('/v1/process?stream=phone', headers=self.headers,
                                          content=b'0123456789').status_code, 413)

    def test_remote_client_upload_preview_and_on_demand_export(self):
        root = Path(self.tmp.name)
        original = root/'phone.tiff'; original.write_bytes(sample_bytes())
        remote = RemoteStack('http://worker.local', TOKEN, 'phone', root/'mac-output')
        real_client = httpx.Client

        def route(request):
            response = self.client.request(request.method, str(request.url),
                                           headers=dict(request.headers), content=request.read())
            return httpx.Response(response.status_code, headers=response.headers, content=response.content)

        transport = httpx.MockTransport(route)
        with patch('starfield.remote.httpx.Client', side_effect=lambda **kw: real_client(transport=transport, **kw)):
            self.assertTrue(remote.health()['ok'])
            result = remote.add_frame(original)
            self.assertTrue(result['accepted'], result)
            self.assertTrue(Path(result['preview']).is_file())
            self.assertIsNone(result['linear'])
            self.assertEqual(remote.add_frame(original)['count'], 1)
            linear = Path(remote.export_linear())
            self.assertEqual(tifffile.imread(linear).shape, (128,128,3))
        self.assertTrue(original.is_file())

    def test_remote_failure_keeps_original(self):
        root = Path(self.tmp.name)
        original = root/'phone.tiff'; original.write_bytes(sample_bytes())
        remote = RemoteStack('http://worker.local', TOKEN, 'phone', root/'mac-output')
        with patch('starfield.remote.httpx.Client', side_effect=ConnectionError('offline')):
            self.assertFalse(remote.add_frame(original)['accepted'])
        self.assertTrue(original.is_file())

    def test_idle_stream_eviction_restores_history(self):
        app = create_app(token=TOKEN, data_dir=Path(self.tmp.name)/'eviction',
                         max_side=128, backend='cpu', max_streams=1)
        with TestClient(app) as client:
            for stream in ['phone', 'canon', 'phone']:
                result = client.post('/v1/process', params={'stream':stream},
                                     headers=self.headers, content=sample_bytes())
                self.assertTrue(result.json()['accepted'], result.text)
                self.assertEqual(result.json()['count'],1)
            self.assertTrue(result.json()['duplicate'])
            self.assertEqual(len(client.get('/v1/health', headers=self.headers).json()['streams']),1)

    def test_interrupted_corrupt_original_is_quarantined_on_restore(self):
        root=Path(self.tmp.name)
        stream_dir=root/'streams'/hashlib.sha256(b'phone').hexdigest()
        frames=stream_dir/'frames';frames.mkdir(parents=True)
        (frames/'00000_corrupt.tiff').write_bytes(b'interrupted bad upload')
        result=self.client.post('/v1/process?stream=phone',headers=self.headers,content=sample_bytes())
        self.assertTrue(result.json()['accepted'], result.text)
        self.assertEqual(result.json()['count'],1)
        self.assertEqual(len(result.json()['restore_warnings']),1)
        self.assertTrue((stream_dir/'rejected-on-restore'/'00000_corrupt.tiff').is_file())


if __name__ == '__main__':
    unittest.main()

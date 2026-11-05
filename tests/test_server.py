import hashlib
import io
import json
import time
import socket

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from starfield.server import create_app

TOKEN = 'test-token-long-enough-for-local-tests'
AUTH = {'Authorization': f'Bearer {TOKEN}'}


def frame():
    rng = np.random.default_rng(42)
    a = np.clip(rng.normal(20, 2, (128, 128, 3)), 0, 255).astype('uint8')
    for x, y in [(20, 20), (50, 70), (100, 100), (35, 95), (90, 40)]:
        a[y-1:y+2, x-1:x+2] = 220
    out = io.BytesIO()
    Image.fromarray(a).save(out, format='PNG')
    return out.getvalue()


def upload(c, data, frame_id='one', device='iphone', **extra):
    sid = c.get('/api/state', headers=AUTH).json()['session']['id']
    return c.put(f'/api/frames/{device}/{frame_id}',
                 params={'session_id': sid, 'filename': 'frame.png'},
                 headers={**AUTH, 'X-Content-SHA256': hashlib.sha256(data).hexdigest(), **extra}, content=data)


def settled(c):
    for _ in range(200):
        state = c.get('/api/state', headers=AUTH).json()
        if state['frames'] and all(f['status'] not in ('queued', 'processing') for f in state['frames']):
            return state
        time.sleep(.025)
    raise AssertionError('processing did not finish')


def test_auth_and_file_containment(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/health').status_code == 200
        assert c.get('/api/state').status_code == 401
        assert c.get('/api/iphone/usb').status_code == 401
        assert c.post('/api/session', json={'name': 'intruder'}).status_code == 401
        assert c.get('/api/files/..%2F..%2Ftoken', headers=AUTH).status_code in (400, 404)


def test_usb_discovery_is_authenticated_and_uses_console_port(tmp_path, monkeypatch):
    def discover(port):
        assert port == 8765
        return {'state': 'disconnected', 'candidates': [], 'message': 'Connect USB'}
    monkeypatch.setattr('starfield.usb_network.detect_usb_network', discover)
    with TestClient(create_app(tmp_path, TOKEN), base_url='http://testserver:8765') as c:
        result = c.get('/api/iphone/usb', headers=AUTH)
        assert result.status_code == 200
        assert result.json()['state'] == 'disconnected'


def test_ingest_dedup_conflict_and_actual_stack(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        data = frame()
        assert upload(c, data).status_code == 201
        assert upload(c, data).status_code == 200
        assert upload(c, data, frame_id='different-id-same-bytes').status_code == 200
        assert upload(c, data + b'changed').status_code == 409
        state = settled(c)
        assert len(state['frames']) == 1
        assert state['stacks']['iphone']['count'] == 1
        assert state['stacks'].get('canon', {}).get('count', 0) == 0
        assert c.get(state['stacks']['iphone']['preview_url'], headers=AUTH).status_code == 200
        assert c.get(state['stacks']['iphone']['linear_url'], headers=AUTH).status_code == 200


def test_checksum_and_corruption_do_not_poison_queue(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert upload(c, frame(), **{'X-Content-SHA256': '0'*64}).status_code == 422
        assert upload(c, b'not an image', frame_id='bad').status_code == 201
        assert upload(c, frame(), frame_id='good').status_code == 201
        state = settled(c)
        statuses = {f['id']: f['status'] for f in state['frames']}
        assert statuses['bad'] in ('error', 'rejected')
        assert statuses['good'] == 'stacked'
        assert state['stacks']['iphone']['count'] == 1


def test_restart_rebuilds_originals_and_preserves_dedup(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        upload(c, frame())
        settled(c)
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/state', headers=AUTH).json()['session']['id'] == sid
        assert settled(c)['stacks']['iphone']['count'] == 1
        assert upload(c, frame()).status_code == 200


def test_sessions_and_reset_keep_originals(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        upload(c, frame())
        settled(c)
        original = list((tmp_path / 'sessions').rglob('*.png'))
        assert c.post('/api/reset', headers=AUTH, json={'device': 'iphone'}).status_code == 200
        assert c.get('/api/state', headers=AUTH).json()['stacks'] == {}
        assert all(p.exists() for p in original)
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
        assert c.post('/api/session', headers=AUTH, json={'name': 'Second'}).status_code == 200
        assert c.get('/api/state', headers=AUTH).json()['session']['id'] != sid


def test_dark_frame_stored_but_never_stacked(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
        response = c.put('/api/frames/iphone/dark-one', params={'session_id': sid,
            'filename': 'dark.png', 'frame_type': 'dark', 'raw_mode': 'bayer_raw'}, headers=AUTH, content=frame())
        assert response.status_code == 201
        state = c.get('/api/state', headers=AUTH).json()
        assert state['frames'][0]['status'] == 'calibration'
        assert state['stacks'] == {}
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/state', headers=AUTH).json()['pending_frames'] == 0


def test_delayed_upload_to_archived_session_is_recoverable(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
        c.post('/api/session', headers=AUTH, json={'name': 'Next night'})
        response = c.put('/api/frames/iphone/delayed', params={'session_id': sid,
            'filename': 'frame.png'}, headers=AUTH, content=frame())
        assert response.status_code == 201
        assert c.get('/api/state', headers=AUTH).json()['total_frames'] == 0
        assert c.post('/api/session/open', headers=AUTH, json={'id': sid}).status_code == 200
        assert settled(c)['stacks']['iphone']['count'] == 1


def test_state_does_not_wait_for_hostname_resolution(tmp_path, monkeypatch):
    def slow_resolver(*args, **kwargs):
        time.sleep(.4)
        return []
    monkeypatch.setattr(socket, 'getaddrinfo', slow_resolver)
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        start = time.monotonic()
        assert c.get('/api/state', headers=AUTH).status_code == 200
        assert time.monotonic() - start < .2


def test_failed_manifest_save_does_not_ack_retry_without_processing(tmp_path, monkeypatch):
    app = create_app(tmp_path, TOKEN)
    hub = app.state.hub
    save = hub.save
    remaining_failures = 1

    def fail_once():
        nonlocal remaining_failures
        if remaining_failures:
            remaining_failures -= 1
            raise OSError('simulated manifest write failure')
        return save()

    monkeypatch.setattr(hub, 'save', fail_once)
    with TestClient(app, raise_server_exceptions=False) as client:
        data = frame()
        assert upload(client, data).status_code == 500
        # Even the failed attempt must retain the original; the phone also keeps it.
        assert list((tmp_path / 'sessions').glob('*/originals/iphone/*.png'))
        assert upload(client, data).status_code == 201
        state = settled(client)
        assert state['stacks']['iphone']['count'] == 1
        assert state['total_frames'] == 1
        manifest_path = tmp_path / 'sessions' / state['session']['id'] / 'session.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        assert len(manifest['frames']) == 1
        assert manifest['frames'][0]['status'] == 'stacked'

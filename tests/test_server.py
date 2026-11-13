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


def test_benchmark_protocol_and_budget_validation(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/benchmark').status_code == 401
        assert c.get('/api/research/protocol').status_code == 401
        assert c.get('/api/benchmark', headers=AUTH).json()['parity'] is None
        protocol = c.get('/api/research/protocol', headers=AUTH).json()
        assert [p['id'] for p in protocol['pipelines']] == ['P0', 'P1', 'P2', 'P3']
        fields = {'group_id': 'night1', 'split': 'test', 'phone_capture_seconds': 30,
                  'canon_capture_seconds': 30, 'comparison_grid_id': 'grid-1', 'reference_set_id': 'deep-a'}
        assert c.put('/api/study', headers=AUTH, json=fields).status_code == 200
        assert c.get('/api/session/manifest', headers=AUTH).json()['session']['study']['phone_capture_seconds'] == 30
        assert c.get('/api/benchmark', headers=AUTH).json()['group_id'] == 'night1'
        assert c.put('/api/study', headers=AUTH, json={**fields, 'phone_capture_seconds': -1}).status_code == 422
        assert c.post('/api/research/run', headers=AUTH, json={'clip_sigma': 1}).status_code == 422
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
        c.post('/api/session', headers=AUTH, json={'name':'another tab'})
        report = c.get('/api/benchmark', headers=AUTH, params={'session_id':sid}).json()
        assert report['session_id'] == sid and report['group_id'] == 'night1'
        assert c.get('/api/benchmark', headers=AUTH, params={'session_id':'unknown'}).status_code == 404


def test_phone_handshake_requires_auth_known_session_and_expires(tmp_path):
    app = create_app(tmp_path, TOKEN)
    with TestClient(app) as c:
        sid = c.get('/api/state', headers=AUTH).json()['session']['id']
        assert c.post('/api/iphone/hello', json={'session_id': sid}).status_code == 401
        assert c.post('/api/iphone/hello', headers=AUTH, json={'session_id': 'wrong'}).status_code == 409
        assert c.post('/api/iphone/hello', headers=AUTH, json={'session_id': sid}).json()['ok']
        assert c.get('/api/state', headers=AUTH).json()['devices']['iphone']['state'] == 'online'
        app.state.hub.phone_hello['timestamp'] -= 80
        assert c.get('/api/state', headers=AUTH).json()['devices']['iphone']['state'] == 'stale'
        c.post('/api/session', headers=AUTH, json={'name': 'next'})
        reply = c.post('/api/iphone/hello', headers=AUTH, json={'session_id': sid}).json()
        assert reply['active_session'] != sid
        assert c.get('/api/state', headers=AUTH).json()['devices']['iphone']['state'] == 'stale'


def test_study_group_cannot_cross_splits_and_manifest_is_private(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/session/manifest').status_code == 401
        study = {'group_id': 'field-night', 'split': 'train', 'artifact': 'defocus', 'focus': 'mild', 'canon_role': 'training_target'}
        assert c.put('/api/study', headers=AUTH, json=study).status_code == 200
        c.post('/api/session', headers=AUTH, json={'name': 'test'})
        assert c.put('/api/study', headers=AUTH, json={**study, 'split': 'test', 'canon_role': 'evaluation_reference'}).status_code == 409
        assert c.put('/api/study', headers=AUTH, json={**study, 'split': 'test'}).status_code == 422
        assert c.put('/api/study', headers=AUTH, json=study).status_code == 200
        assert c.get('/api/session/manifest', headers=AUTH).json()['session']['study']['group_id'] == 'field-night'


def test_research_uses_phone_only_and_provides_downloadable_result(tmp_path):
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.post('/api/research/run', headers=AUTH, json={}).status_code == 422
        upload(c, frame(), device='canon')
        settled(c)
        assert c.post('/api/research/run', headers=AUTH, json={}).status_code == 422
        receipt = upload(c, frame()).json()
        assert receipt['device'] == 'iphone' and receipt['session_id']
        settled(c)
        assert c.post('/api/research/run', headers=AUTH, json={'max_side': 128, 'iterations': 2}).status_code == 200
        for _ in range(200):
            research = c.get('/api/state', headers=AUTH).json()['research']
            if not research['running']:
                break
            time.sleep(.025)
        assert research['state'] == 'complete', research
        assert research['result']['frames_used'] == 1
        for url in research['result']['preview_urls']:
            assert c.get(url, headers=AUTH).status_code == 200
        url = research['result']['summary_url']
        assert c.get(url).status_code == 401
        assert c.get(url, headers=AUTH).json()['input_sha256'] == [receipt['sha256']]
        c.post('/api/session', headers=AUTH, json={'name': 'fresh'})
        assert c.get('/api/state', headers=AUTH).json()['research']['state'] == 'idle'


def test_capture_metadata_survives_receipt_and_rejects_bad_header(tmp_path):
    import base64
    metadata = {'phone_capture_id': 'night-focus-normal', 'device_iso_at_request': 800,
                'device_exposure_seconds_at_request': 1.0, 'lens_position_at_request': .97}
    header = base64.b64encode(json.dumps(metadata).encode()).decode()
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        receipt = upload(c, frame(), **{'X-Capture-Metadata': header})
        assert receipt.status_code == 201
        assert receipt.json()['capture_metadata'] == metadata
        settled(c)
        assert c.get('/api/session/manifest', headers=AUTH).json()['frames'][0]['capture_metadata'] == metadata
        assert upload(c, frame(), **{'X-Capture-Metadata': 'not-base64'}).status_code == 422
        assert upload(c, frame(), device='canon', **{'X-Capture-Metadata': header}).status_code == 422


def test_direct_capture_and_folder_watch_are_mutually_exclusive(tmp_path, monkeypatch):
    app = create_app(tmp_path/'data', TOKEN)
    folder = tmp_path/'eos'; folder.mkdir()
    with TestClient(app) as c:
        hub = app.state.hub
        monkeypatch.setattr(hub.canon, 'status', lambda: {'running': True})
        assert c.post('/api/watch/start', headers=AUTH, json={'path': str(folder), 'device': 'canon'}).status_code == 409
        monkeypatch.setattr(hub.canon, 'status', lambda: {'running': False})
        monkeypatch.setattr(hub.watcher, 'status', lambda: {'running': True})
        assert c.post('/api/canon/start', headers=AUTH, json={}).status_code == 409
        assert c.get('/api/canon/detect', headers=AUTH).status_code == 409


def test_diagnostics_requires_auth_and_omits_token(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.diagnostics.connection_diagnostics', lambda: {'platform': 'Darwin', 'driver': {}, 'usb_devices': []})
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        assert c.get('/api/diagnostics').status_code == 401
        result = c.get('/api/diagnostics', headers=AUTH)
        assert result.status_code == 200 and TOKEN not in result.text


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

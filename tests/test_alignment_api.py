import io
import time
import threading

import numpy as np
from PIL import Image
from fastapi.testclient import TestClient

from starfield.server import create_app

TOKEN = 'alignment-tests-private-long-token'
AUTH = {'Authorization': f'Bearer {TOKEN}'}


def setup_pair(c):
    state = c.get('/api/state', headers=AUTH).json()
    sid = state['session']['id']
    c.post('/api/iphone/hello', headers=AUTH, json={'session_id': sid})
    frames = {}
    for index, device in enumerate(('canon', 'iphone')):
        data = io.BytesIO()
        Image.fromarray(np.full((64, 64, 3), 30+index, np.uint8)).save(data, format='PNG')
        reply = c.put(f'/api/frames/{device}/ref-{device}', headers=AUTH, content=data.getvalue(),
                      params={'session_id': sid, 'filename': f'{device}.png'})
        assert reply.status_code == 201, reply.text
        frames[device+'_frame_id'] = reply.json()['id']
    for _ in range(100):
        state = c.get('/api/state', headers=AUTH).json()
        if not state['busy'] and not state['queue_count']:
            break
        time.sleep(.03)
    return {'session_id': sid, 'epoch': state['alignment']['epoch'], **frames, 'confirm_current_setup': True}


def fake_alignment(a, b, output, max_side):
    output.mkdir(parents=True, exist_ok=True)
    return {'matched_stars': 12, 'fit_rms_px': .3, 'crop_xywh': [2, 2, 60, 60],
            'photometrically_calibrated': False}


def test_epoch_bound_calibration_and_phone_reconnect(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.alignment.align_pair', fake_alignment)
    app = create_app(tmp_path, TOKEN)
    with TestClient(app) as c:
        assert c.post('/api/alignment/run', json={}).status_code == 401
        payload = setup_pair(c)
        assert c.post('/api/alignment/run', headers=AUTH, json={**payload, 'confirm_current_setup': False}).status_code == 422
        reply = c.post('/api/alignment/run', headers=AUTH, json=payload)
        assert reply.status_code == 200, reply.text
        result = reply.json()
        assert result['state'] == 'complete'
        url = result['result']['summary_url']
        assert c.get(url).status_code == 401
        assert c.get(url, headers=AUTH).json()['references']['canon']['sha256']
        # Routine heartbeats retain the same calibration.
        c.post('/api/iphone/hello', headers=AUTH, json={'session_id': payload['session_id']})
        assert c.get('/api/state', headers=AUTH).json()['alignment']['epoch'] == payload['epoch']
        app.state.hub.phone_hello['timestamp'] -= 80
        state = c.get('/api/state', headers=AUTH).json()['alignment']
        assert state['state'] == 'required' and not state['references']['iphone']
        assert c.post('/api/alignment/run', headers=AUTH, json=payload).status_code == 409
        assert c.get(url, headers=AUTH).status_code == 200  # Historical provenance remains readable.


def test_reset_and_session_change_do_not_reuse_old_references(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.alignment.align_pair', fake_alignment)
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        payload = setup_pair(c)
        reset = c.post('/api/alignment/reset', headers=AUTH, json={'session_id': payload['session_id'], 'epoch': payload['epoch']})
        assert reset.status_code == 200
        new_epoch = reset.json()['epoch']
        assert new_epoch != payload['epoch']
        assert c.post('/api/alignment/run', headers=AUTH, json={**payload, 'epoch': new_epoch}).status_code == 409
        c.post('/api/session', headers=AUTH, json={'name': 'new sky'})
        assert c.post('/api/alignment/run', headers=AUTH, json=payload).status_code == 409


def test_reconnect_during_computation_cannot_publish_stale_result(tmp_path, monkeypatch):
    entered, finish = threading.Event(), threading.Event()
    def slow(*args, **kwargs):
        entered.set()
        assert finish.wait(10)
        return fake_alignment(*args, **kwargs)
    monkeypatch.setattr('starfield.alignment.align_pair', slow)
    app = create_app(tmp_path, TOKEN)
    with TestClient(app) as c:
        payload = setup_pair(c)
        replies = []
        thread = threading.Thread(target=lambda: replies.append(c.post('/api/alignment/run', headers=AUTH, json=payload)))
        thread.start()
        try:
            assert entered.wait(10)
            assert c.post('/api/session', headers=AUTH, json={'name': 'race'}).status_code == 409
            assert c.post('/api/retry', headers=AUTH, json={'device': 'iphone'}).status_code == 409
            app.state.hub.phone_hello['timestamp'] -= 80
            c.get('/api/state', headers=AUTH)
        finally:
            finish.set(); thread.join(15)
        assert replies[0].status_code == 409
        assert c.get('/api/state', headers=AUTH).json()['alignment']['state'] == 'required'


def test_actual_pair_assets_and_restart_invalidation(tmp_path):
    import cv2
    import hashlib
    app = create_app(tmp_path, TOKEN)
    with TestClient(app) as c:
        state = c.get('/api/state', headers=AUTH).json()
        sid = state['session']['id']
        rng = np.random.default_rng(7)
        original = np.full((400, 450, 3), .015, np.float32)
        for x, y in rng.uniform([20, 20], [430, 380], (70, 2)).astype(int):
            original[y, x] = rng.uniform(.3, 1)
        original = cv2.GaussianBlur(original, (0, 0), .9)
        matrix = cv2.getRotationMatrix2D((225, 200), 25, .8)
        ids, digests = {}, {}
        for device, pixels in [('canon', original), ('iphone', cv2.warpAffine(original, matrix, (450, 400)))]:
            data = io.BytesIO(); Image.fromarray((pixels*255).astype(np.uint8)).save(data, format='PNG')
            ids[device+'_frame_id'] = device+'-actual'
            digests[device] = hashlib.sha256(data.getvalue()).hexdigest()
            assert c.put(f'/api/frames/{device}/{device}-actual', headers=AUTH, content=data.getvalue(),
                         params={'session_id': sid, 'filename':device+'.png'}).status_code == 201
        for _ in range(100):
            state = c.get('/api/state', headers=AUTH).json()
            if not state['busy'] and not state['queue_count']: break
            time.sleep(.03)
        payload = {'session_id':sid, 'epoch':state['alignment']['epoch'], **ids, 'confirm_current_setup':True, 'max_side':512}
        reply = c.post('/api/alignment/run', headers=AUTH, json=payload)
        assert reply.status_code == 200, reply.text
        report = reply.json()['result']
        for url in report['preview_urls']+report['linear_urls']:
            assert c.get(url).status_code == 401
            response = c.get(url, headers=AUTH)
            assert response.status_code == 200 and len(response.content) > 100
        manifest = c.get('/api/session/manifest', headers=AUTH).json()
        assert {f['device']:f['sha256'] for f in manifest['frames']} == digests
    with TestClient(create_app(tmp_path, TOKEN)) as c:
        state = c.get('/api/state', headers=AUTH).json()['alignment']
        assert state['epoch'] != payload['epoch'] and state['state'] == 'required'
        assert c.get(report['summary_url'], headers=AUTH).status_code == 200


def test_canon_probe_and_error_invalidate_current_pair(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.alignment.align_pair', fake_alignment)
    app = create_app(tmp_path, TOKEN)
    with TestClient(app) as c:
        payload = setup_pair(c)
        assert c.post('/api/alignment/run', headers=AUTH, json=payload).status_code == 200
        monkeypatch.setattr(app.state.hub.canon, 'detect', lambda port: ['Canon usb:001,002'])
        assert c.get('/api/canon/detect', headers=AUTH).status_code == 200
        state = c.get('/api/state', headers=AUTH).json()['alignment']
        assert state['epoch'] != payload['epoch'] and state['state'] == 'required'
        epoch = state['epoch']
        old_status = app.state.hub.canon.status()
        monkeypatch.setattr(app.state.hub.canon, 'status', lambda: {**old_status, 'error':'Disconnected'})
        state = c.get('/api/state', headers=AUTH).json()['alignment']
        assert state['epoch'] != epoch
        assert c.get('/api/state', headers=AUTH).json()['alignment']['epoch'] == state['epoch']

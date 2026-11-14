"""Authenticated field hub: durable originals, serial bounded preview processing."""
from __future__ import annotations

import asyncio
import base64
import binascii
import math
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import threading
import time
import uuid
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .devices import CanonCapture, StableFolderWatcher, IMAGE_SUFFIXES
from .processing import LiveStack
from .alignment_api import AlignmentState, install_alignment_routes
from .pairs_api import install_pair_routes

MAX_UPLOAD = 256 * 1024 * 1024
MAX_FRAMES = 4096
DEVICES = {'canon', 'iphone'}
IDENTIFIER = re.compile(r'^[A-Za-z0-9_-]{1,128}$')


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex[:8] + '.tmp')
    try:
        with temp.open('w', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(4):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                # Windows indexers/backup clients can briefly hold the target.
                # A persistent error is still raised so upload cannot be ACKed.
                if attempt == 3:
                    raise
                time.sleep(.025 * (attempt + 1))
    finally:
        temp.unlink(missing_ok=True)


def load_token(data_dir):
    path = data_dir / 'access-token'
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32), encoding='utf-8')
        path.chmod(0o600)
    return path.read_text(encoding='utf-8').strip()


class Hub:
    def __init__(self, root, token=None, max_side=2048):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / 'sessions').mkdir(exist_ok=True)
        (self.root / 'incoming').mkdir(exist_ok=True)
        self.token = token or os.getenv('STARFIELD_TOKEN') or load_token(self.root)
        if len(self.token) < 24:
            raise ValueError('Use an access token with at least 24 characters.')
        self.max_side = max_side
        self.lock = threading.RLock()
        self.jobs = queue.Queue()
        self.busy = False
        self.stopping = threading.Event()
        self.engines = {}
        self.stacks = {}
        self.logs = []
        self.last_phone = None
        self.phone_hello = None
        self.analysis = {'state': 'idle', 'running': False}
        self.analysis_thread = None
        self.checking_canon = False
        self.alignment = AlignmentState()
        self.addresses = []
        self.canon, self.watcher = CanonCapture(), StableFolderWatcher()
        self.remote_url = os.getenv('STARFIELD_REMOTE_URL', '').rstrip('/')
        self.remote_token = os.getenv('STARFIELD_REMOTE_TOKEN', '')
        if self.remote_url and not self.remote_token:
            raise ValueError('STARFIELD_REMOTE_TOKEN is required for a remote worker.')
        pointer = self.root / 'current.json'
        if pointer.exists():
            sid = json.loads(pointer.read_text())['id']
            if not IDENTIFIER.fullmatch(sid):
                raise ValueError('Invalid saved session identifier')
            self.document = json.loads((self.root / 'sessions' / sid / 'session.json').read_text(encoding='utf-8'))
            # Replay original files into a fresh stream; never resume with an empty
            # accumulator while displaying the previous count.
            self.document['generation'] = uuid.uuid4().hex
            for item in self.document['frames']:
                if item['status'] not in ('excluded', 'calibration'):
                    item.update(status='queued', error=None)
                    self.jobs.put(item)
            self.save()
        else:
            self.new_session('First light')
        self.thread = threading.Thread(target=self.process, name='stack-queue', daemon=True)
        self.discovery = threading.Thread(target=self.discover_addresses, name='lan-discovery', daemon=True)

    def discover_addresses(self):
        # macOS hostname/mDNS lookup can take tens of seconds without a resolver.
        # Never perform it in a status request or wait for it during shutdown.
        while not self.stopping.is_set():
            try:
                addresses = sorted({r[4][0] for r in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                                    if not r[4][0].startswith('127.')})
                with self.lock:
                    self.addresses = addresses
            except OSError:
                pass
            self.stopping.wait(60)

    def save(self):
        folder = self.root / 'sessions' / self.document['session']['id']
        folder.mkdir(parents=True, exist_ok=True)
        atomic_json(folder / 'session.json', self.document)
        pointer = self.root / 'current.json'
        sid = self.document['session']['id']
        if not pointer.exists() or json.loads(pointer.read_text(encoding='utf-8'))['id'] != sid:
            atomic_json(pointer, {'id': sid})

    def log(self, message, level='info'):
        with self.lock:
            self.logs.append({'time': now(), 'message': str(message), 'level': level})
            self.logs = self.logs[-100:]

    def idle_required(self):
        if self.busy or not self.jobs.empty() or self.canon.status()['running'] or self.watcher.status()['running'] or self.analysis['running'] or self.checking_canon or self.alignment.running:
            raise HTTPException(409, 'Stop acquisition and wait for queued frames before changing sessions or resetting.')

    def new_session(self, name):
        with self.lock:
            self.idle_required()
            self.document = {'session': {'id': uuid.uuid4().hex, 'name': name, 'created_at': now()},
                             'generation': uuid.uuid4().hex, 'frames': []}
            self.engines, self.stacks = {}, {}
            self.analysis = {'state': 'idle', 'running': False}
            self.alignment.reset('New session. Connect both devices, then take a fresh reference pair.')
            self.save()
            return self.document['session']

    def open_session(self, sid):
        if not IDENTIFIER.fullmatch(sid):
            raise HTTPException(422, 'Invalid session ID')
        with self.lock:
            self.idle_required()
            path = self.root / 'sessions' / sid / 'session.json'
            if not path.is_file():
                raise HTTPException(404, 'Session not found')
            self.document = json.loads(path.read_text(encoding='utf-8'))
            self.document['generation'] = uuid.uuid4().hex
            self.engines, self.stacks = {}, {}
            self.analysis = {'state': 'idle', 'running': False}
            self.alignment.reset('Session opened. Take a fresh pair to calibrate the current device setup.')
            for item in self.document['frames']:
                if item['status'] not in ('excluded', 'calibration'):
                    item.update(status='queued', error=None)
                    self.jobs.put(item)
            self.save()
            return self.document['session']

    def reset(self, device):
        with self.lock:
            self.idle_required()
            for item in self.document['frames']:
                if item['device'] == device:
                    item['status'] = 'excluded'
            self.document['generation'] = uuid.uuid4().hex
            self.engines.pop(device, None)
            self.stacks.pop(device, None)
            self.alignment.reset('Stack reset. Take a fresh reference pair for the current setup.')
            self.save()
            self.log(f'{device}: started a new stack; original files retained.')

    def ingest(self, temp, device, frame_id, filename, digest, session_id, captured_at=None,
               frame_type='light', raw_mode='unknown', capture_metadata=None):
        with self.lock:
            if self.stopping.is_set():
                raise HTTPException(503, 'Server is stopping; retry after restart.')
            active = session_id == self.document['session']['id']
            if active and (self.analysis['running'] or self.alignment.running):
                raise HTTPException(503, 'Research or alignment run in progress; retry this frame after it completes.')
            target = self.document
            archive = self.root / 'sessions' / session_id / 'session.json'
            if not active:
                if not archive.is_file():
                    raise HTTPException(409, 'Unknown session. Use a session ID from this Mac.')
                target = json.loads(archive.read_text(encoding='utf-8'))
            for item in target['frames']:
                if item['device'] == device and item['id'] == frame_id:
                    if item['sha256'] != digest:
                        raise HTTPException(409, 'This frame ID already has different content.')
                    return item.copy(), False
            for item in target['frames']:
                if item['device'] == device and item['sha256'] == digest:
                    return item.copy(), False
            if len(target['frames']) >= MAX_FRAMES:
                raise HTTPException(413, 'Session limit reached; create a new session after processing finishes.')
            if active and self.jobs.qsize() >= 128:
                raise HTTPException(503, 'Processing queue is full; original remains on device, retry later.')
            suffix = Path(filename).suffix.lower()
            destination = self.root / 'sessions' / session_id / 'originals' / device / (frame_id + suffix)
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temp, destination)
            item = {'id': frame_id, 'device': device, 'filename': filename, 'sha256': digest,
                    'path': str(destination.relative_to(self.root)), 'received_at': now(),
                    'captured_at': captured_at, 'bytes': destination.stat().st_size,
                    'frame_type': frame_type, 'raw_mode': raw_mode,
                    'capture_metadata': capture_metadata,
                    'status': 'calibration' if frame_type == 'dark' else 'queued', 'error': None}
            target['frames'].append(item)
            try:
                if active:
                    self.save()
                else:
                    atomic_json(archive, target)
                    self.log(f'Saved delayed {device} upload to archived session {session_id}; reopen it to stack.')
            except Exception:
                # A failed manifest save must not make the next retry look
                # acknowledged. Keep the original on disk for recovery.
                target['frames'].remove(item)
                raise
            # Acknowledge only after the durable file and manifest exist.
            if active and frame_type == 'light':
                self.jobs.put(item)
            if device == 'iphone':
                self.last_phone = now()
            return item.copy(), True

    def ingest_path(self, path, device, session_id):
        path = Path(path)
        if path.stat().st_size > MAX_UPLOAD:
            raise ValueError('File exceeds the 256 MiB upload limit')
        temp = self.root / 'incoming' / (uuid.uuid4().hex + '.part')
        digest = hashlib.sha256()
        try:
            with path.open('rb') as source, temp.open('wb') as out:
                total = 0
                while chunk := source.read(1024*1024):
                    total += len(chunk)
                    if total > MAX_UPLOAD:
                        raise ValueError('File grew beyond upload limit')
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            # Content identity prevents repeated watcher notifications accumulating twice.
            return self.ingest(temp, device, digest.hexdigest(), path.name, digest.hexdigest(), session_id)
        finally:
            temp.unlink(missing_ok=True)

    def engine(self, device):
        if device not in self.engines:
            sid = self.document['session']['id']
            stream = f'{sid}-{device}-{self.document["generation"]}'
            folder = self.root / 'sessions' / sid / 'outputs' / device / self.document['generation']
            if self.remote_url:
                from .remote import RemoteStack
                self.engines[device] = RemoteStack(self.remote_url, self.remote_token, stream, folder)
            else:
                self.engines[device] = LiveStack(folder, max_side=self.max_side, backend='cpu')
        return self.engines[device]

    def process(self):
        while not self.stopping.is_set():
            try:
                with self.lock:
                    item = self.jobs.get_nowait()
                    self.busy = True
                    item['status'] = 'processing'
            except queue.Empty:
                self.stopping.wait(.05)
                continue
            try:
                with self.lock:
                    self.save()
                    engine = self.engine(item['device'])
                result = engine.add_frame(self.root / item['path'])
                with self.lock:
                    item['status'] = 'stacked' if result.get('accepted') else 'rejected'
                    item['error'] = result.get('reason')
                    if result.get('accepted'):
                        result = dict(result)
                        for key in ('preview', 'linear'):
                            value = result.pop(key, None)
                            if value:
                                result[key + '_url'] = '/api/files/' + Path(value).resolve().relative_to(self.root / 'sessions').as_posix()
                        if self.remote_url:
                            result['linear_url'] = f'/api/export/{item["device"]}'
                        result.pop('remote_linear_url', None)
                        self.stacks[item['device']] = result
                    self.log(f'{item["device"]}: {item["filename"]} — {item["status"]}')
            except Exception as exc:
                with self.lock:
                    item.update(status='error', error=str(exc))
                    self.log(f'{item["device"]}: {exc}', 'error')
            finally:
                with self.lock:
                    self.busy = False
                    try:
                        self.save()
                    except OSError as exc:
                        self.log(f'Cannot persist processing status; originals retained: {exc}', 'error')
                    self.jobs.task_done()

    def state(self):
        with self.lock:
            phone = {'state': 'waiting', 'message': 'Phone app connection has not been verified', 'last_seen': self.last_phone}
            if self.phone_hello:
                age = time.time() - self.phone_hello['timestamp']
                same = self.phone_hello['session_id'] == self.document['session']['id']
                phone.update(state='online' if age < 75 and same else 'stale',
                             message=('Phone handshake verified' if same else 'Phone targets another session. Update the session ID on your phone.') if age < 75 else 'Phone heartbeat expired. Check the network and keep StarCapture in the foreground.',
                             last_heartbeat=self.phone_hello['time'], target_session=self.phone_hello['session_id'])
            elif self.last_phone:
                phone.update(state='received', message='Photos were received earlier; the current app connection is unverified')
            return json.loads(json.dumps({'session': self.document['session'],
                'devices': {'canon': self.canon.status(), 'watcher': self.watcher.status(),
                            'iphone': phone},
                'research': self.analysis if self.analysis['running'] else self.document.get('research', self.analysis),
                'alignment': self.alignment.snapshot(self),
                'frames': [{k: v for k, v in item.items() if k != 'path'} for item in self.document['frames'][-300:]],
                'stacks': self.stacks, 'logs': self.logs, 'queue_count': self.jobs.qsize(), 'busy': self.busy,
                'total_frames': len(self.document['frames']),
                'pending_frames': sum(f['status'] in ('queued', 'processing') for f in self.document['frames']),
                'failed_frames': sum(f['status'] in ('rejected', 'error') for f in self.document['frames']),
                'remote': {'configured': bool(self.remote_url), 'mode': 'remote' if self.remote_url else 'local CPU'},
                'limits': {'max_upload_bytes': MAX_UPLOAD, 'working_max_side': self.max_side, 'max_session_frames': MAX_FRAMES}}))

    def close(self):
        self.stopping.set()
        self.canon.stop()
        self.watcher.stop()
        if self.thread.is_alive():
            self.thread.join(timeout=30)
        if self.analysis_thread and self.analysis_thread.is_alive():
            self.analysis_thread.join(timeout=30)


class SessionInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class OpenSessionInput(BaseModel):
    id: str


class CaptureInput(BaseModel):
    interval_seconds: float = Field(default=1, ge=0, le=3600)
    frames: int = Field(default=0, ge=0, le=4096)
    port: str | None = Field(default=None, pattern=r'^usb:\d+,\d+$')


class PhoneHello(BaseModel):
    session_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,128}$')


class StudyInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    group_id: str = Field(min_length=1, max_length=80, pattern=r'^[A-Za-z0-9_-]+$')
    split: Literal['unassigned', 'train', 'validation', 'test'] = 'unassigned'
    artifact: Literal['pilot', 'noise', 'defocus', 'gradient'] = 'pilot'
    focus: Literal['unknown', 'normal', 'mild', 'moderate'] = 'unknown'
    phone_role: Literal['pilot', 'custom_burst', 'native_night'] = 'pilot'
    canon_role: Literal['unassigned', 'training_target', 'evaluation_reference', 'c1_single', 'c2_matched_stack'] = 'unassigned'
    notes: str = Field(default='', max_length=2000)
    phone_capture_seconds: float | None = Field(default=None, gt=0, le=86400, allow_inf_nan=False)
    canon_capture_seconds: float | None = Field(default=None, gt=0, le=86400, allow_inf_nan=False)
    comparison_grid_id: str = Field(default='', max_length=100)
    reference_set_id: str = Field(default='', max_length=100)


class ResearchInput(BaseModel):
    max_side: int = Field(default=1024, ge=128, le=1536)
    iterations: int = Field(default=10, ge=1, le=30)
    psf_sigma: float = Field(default=1.5, ge=.4, le=5)
    h0_sigma: float = Field(default=.8, ge=.4, le=5)
    clip_sigma: float = Field(default=3, ge=2, le=8)


class DeviceInput(BaseModel):
    device: str


class WatchInput(DeviceInput):
    path: str = Field(min_length=1, max_length=4096)


def device_check(device):
    if device not in DEVICES:
        raise HTTPException(422, 'Device must be iphone or canon.')


def create_app(data_dir=None, token=None, max_side=2048):
    hub = Hub(data_dir or os.getenv('STARFIELD_DATA_DIR', '~/.starfield-studio'), token, max_side)

    @asynccontextmanager
    async def lifespan(app):
        hub.thread.start()
        hub.discovery.start()
        yield
        await asyncio.to_thread(hub.close)

    app = FastAPI(title='Starfield Studio', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.hub = hub
    install_alignment_routes(app, hub, atomic_json)
    install_pair_routes(app)
    uploads = asyncio.Semaphore(2)

    @app.middleware('http')
    async def protect(request, call_next):
        if request.url.path.startswith('/api/') and request.url.path != '/api/health':
            given = request.headers.get('authorization', '')
            if not hmac.compare_digest(given, 'Bearer ' + hub.token):
                return JSONResponse({'detail': 'Enter the access token shown by the Mac launcher.'}, status_code=401)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
        return response

    @app.get('/api/health')
    def health():
        return {'ok': True, 'service': 'Starfield Studio', 'version': '0.1.0'}

    @app.get('/api/state')
    def state(request: Request):
        data = hub.state()
        port = request.url.port or 80
        data['connection_urls'] = [f'http://{address}:{port}' for address in hub.addresses]
        return data

    @app.post('/api/session')
    def session(body: SessionInput):
        return hub.new_session(body.name)

    @app.get('/api/iphone/usb')
    def iphone_usb(request: Request):
        from .usb_network import detect_usb_network
        return detect_usb_network(request.url.port or 80)

    @app.post('/api/iphone/hello')
    def iphone_hello(body: PhoneHello):
        with hub.lock:
            if not (hub.root / 'sessions' / body.session_id / 'session.json').is_file():
                raise HTTPException(409, 'Unknown session ID. Copy a session ID from this Mac.')
            stamp = now()
            previous = hub.phone_hello
            if not previous or previous['session_id'] != body.session_id or time.time()-previous['timestamp'] >= 75:
                hub.alignment.reset('Phone connection established or changed. Take a fresh reference pair after both devices are connected.')
            hub.alignment.phone_expired = False
            hub.phone_hello = {'session_id': body.session_id, 'timestamp': time.time(), 'time': stamp}
            return {'ok': True, 'service': 'Starfield Studio', 'session_id': body.session_id,
                    'active_session': hub.document['session']['id'], 'server_time': stamp}

    @app.get('/api/diagnostics')
    def diagnostics():
        from .diagnostics import connection_diagnostics
        report = connection_diagnostics()
        report['captured_at'] = now()
        # Deliberately omit tokens, frame filenames and acquisition directories.
        report['canon'] = {k: v for k, v in hub.canon.status().items()
                           if k in ('state', 'devices', 'selected_port', 'model', 'checked_at', 'last_operation', 'error_code')}
        report['iphone'] = hub.state()['devices']['iphone']
        return report

    @app.put('/api/study')
    def study(body: StudyInput):
        with hub.lock:
            hub.idle_required()
            if body.canon_role == 'training_target' and body.split in ('test', 'validation'):
                raise HTTPException(422, 'Training targets must not be assigned to validation/test groups.')
            for path in (hub.root / 'sessions').glob('*/session.json'):
                other = json.loads(path.read_text(encoding='utf-8'))['session']
                meta = other.get('study', {})
                if other['id'] != hub.document['session']['id'] and meta.get('group_id') == body.group_id and meta.get('split') != body.split:
                    raise HTTPException(409, 'All sessions in a capture group must use the same split; related focus series and references stay together.')
            previous = hub.document['session'].get('study')
            hub.document['session']['study'] = body.model_dump()
            try:
                hub.save()
            except Exception:
                if previous is None:
                    hub.document['session'].pop('study', None)
                else:
                    hub.document['session']['study'] = previous
                raise
            return body.model_dump()

    @app.get('/api/session/manifest')
    def manifest():
        with hub.lock:
            return JSONResponse(hub.document, headers={'Content-Disposition': 'attachment; filename="session-manifest.json"'})

    @app.get('/api/benchmark')
    def benchmark(session_id: str | None = None):
        from .protocol import benchmark_report
        with hub.lock:
            sid = session_id or hub.document['session']['id']
            if not IDENTIFIER.fullmatch(sid):
                raise HTTPException(422, 'Invalid session ID')
            documents = [json.loads(path.read_text(encoding='utf-8'))
                         for path in (hub.root / 'sessions').glob('*/session.json')]
            if not any(d['session']['id'] == sid for d in documents):
                raise HTTPException(404, 'Session not found')
            return benchmark_report(documents, sid)

    @app.get('/api/research/protocol')
    def protocol():
        from .protocol import research_protocol
        return research_protocol()

    @app.post('/api/research/run')
    def research_run(body: ResearchInput):
        from .research import run_classical
        with hub.lock:
            hub.idle_required()
            frames = [f.copy() for f in hub.document['frames'] if f['device'] == 'iphone'
                      and f.get('frame_type', 'light') == 'light' and f['status'] != 'excluded']
            if not frames or len(frames) > 64:
                raise HTTPException(422, 'Research diagnostic needs 1–64 phone light frames; Canon is never an input.')
            sid = hub.document['session']['id']
            run_id = uuid.uuid4().hex
            folder = hub.root / 'sessions' / sid / 'research' / run_id
            study_metadata = hub.document['session'].get('study', {}).copy()
            hub.analysis = {'state': 'running', 'running': True, 'id': run_id, 'session_id': sid}
            def work():
                try:
                    result = run_classical([hub.root / f['path'] for f in frames], folder, **body.model_dump())
                    result['study'] = study_metadata
                    from .protocol import research_protocol
                    result['protocol'] = research_protocol()
                    result['input_sha256'] = [f['sha256'] for f in frames]
                    result['session_id'], result['id'] = sid, run_id
                    atomic_json(folder / 'run.json', result)
                    prefix = f'/api/files/{sid}/research/{run_id}/'
                    result['preview_urls'] = [prefix+p for p in result['previews']]
                    result['linear_urls'] = [prefix+p.name for p in sorted(folder.glob('*.tiff'))]
                    result['summary_url'] = f'/api/research/result/{sid}/{run_id}'
                    with hub.lock:
                        hub.analysis = {'state': 'complete', 'running': False, 'id': run_id, 'result': result}
                        hub.document['research'] = hub.analysis
                        hub.save()
                        hub.log('Phone-only classical diagnostic complete; learned models and reference scoring are not available.')
                except Exception as error:
                    with hub.lock:
                        hub.analysis = {'state': 'error', 'running': False, 'error': str(error), 'id': run_id}
                        hub.document['research'] = hub.analysis
                        hub.save()
                        hub.log(f'Research run failed: {error}', 'error')
            hub.analysis_thread = threading.Thread(target=work, name='research-run', daemon=True)
            hub.analysis_thread.start()
            return hub.analysis.copy()

    @app.get('/api/research/result/{sid}/{run_id}')
    def research_result(sid: str, run_id: str):
        if not IDENTIFIER.fullmatch(sid) or not IDENTIFIER.fullmatch(run_id):
            raise HTTPException(422, 'Invalid identifier')
        path = hub.root / 'sessions' / sid / 'research' / run_id / 'run.json'
        if not path.is_file():
            raise HTTPException(404, 'Research run not found')
        return FileResponse(path, media_type='application/json', filename='research-run.json')

    @app.get('/api/sessions')
    def sessions():
        with hub.lock:
            entries = [json.loads(p.read_text(encoding='utf-8'))['session']
                       for p in (hub.root / 'sessions').glob('*/session.json')]
        return {'sessions': sorted(entries, key=lambda x: x['created_at'], reverse=True)}

    @app.post('/api/session/open')
    def open_session(body: OpenSessionInput):
        return hub.open_session(body.id)

    @app.post('/api/reset')
    def reset(body: DeviceInput):
        device_check(body.device)
        hub.reset(body.device)
        return {'ok': True}

    @app.post('/api/retry')
    def retry(body: DeviceInput):
        device_check(body.device)
        with hub.lock:
            if hub.analysis['running'] or hub.alignment.running:
                raise HTTPException(409, 'Wait for research/alignment before retrying live processing.')
            count = 0
            for item in hub.document['frames']:
                if item['device'] == body.device and item['status'] in ('error', 'rejected'):
                    if hub.jobs.qsize() >= 128:
                        break
                    item.update(status='queued', error=None)
                    hub.jobs.put(item)
                    count += 1
            hub.save()
        return {'queued': count}

    @app.put('/api/frames/{device}/{frame_id}')
    async def frame_upload(request: Request, device: str, frame_id: str, session_id: str,
                           filename: str, captured_at: str | None = None,
                           frame_type: str = 'light', raw_mode: str = 'unknown'):
        device_check(device)
        if frame_type not in ('light', 'dark') or raw_mode not in ('unknown', 'bayer_raw', 'apple_proraw'):
            raise HTTPException(422, 'Invalid frame type or RAW mode')
        if not IDENTIFIER.fullmatch(frame_id) or not IDENTIFIER.fullmatch(session_id):
            raise HTTPException(422, 'Invalid frame or session identifier')
        if len(filename) > 240 or '/' in filename or '\\' in filename or Path(filename).suffix.lower() not in IMAGE_SUFFIXES:
            raise HTTPException(422, 'Use a RAW, TIFF, PNG, JPEG or HEIC filename without directory components.')
        if captured_at and len(captured_at) > 100:
            raise HTTPException(422, 'Invalid capture timestamp')
        claimed = request.headers.get('x-content-sha256')
        if claimed and not re.fullmatch('[a-fA-F0-9]{64}', claimed):
            raise HTTPException(422, 'Invalid SHA-256 header')
        capture_metadata = None
        metadata_header = request.headers.get('x-capture-metadata')
        if metadata_header:
            allowed = {'phone_capture_id', 'request_utc', 'callback_utc', 'requested_exposure_seconds',
                       'requested_iso', 'device_exposure_seconds_at_request', 'device_iso_at_request',
                       'lens_position_at_request', 'lens_aperture_at_request', 'raw_width', 'raw_height'}
            try:
                if len(metadata_header) > 5500 or device != 'iphone':
                    raise ValueError('Invalid metadata size or device')
                capture_metadata = json.loads(base64.b64decode(metadata_header, validate=True))
                if not isinstance(capture_metadata, dict) or not set(capture_metadata).issubset(allowed):
                    raise ValueError('Invalid metadata keys')
                for value in capture_metadata.values():
                    if value is None:
                        continue
                    if isinstance(value, str) and len(value) <= 250:
                        continue
                    if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value):
                        continue
                    raise ValueError('Invalid metadata value')
            except (ValueError, TypeError, binascii.Error, UnicodeDecodeError, OverflowError) as error:
                raise HTTPException(422, 'Invalid capture metadata header') from error
        async with uploads:
            temp = hub.root / 'incoming' / (uuid.uuid4().hex + '.part')
            digest, size = hashlib.sha256(), 0
            try:
                if shutil.disk_usage(hub.root).free < MAX_UPLOAD + 256*1024*1024:
                    raise HTTPException(507, 'Not enough free disk space.')
                with temp.open('wb') as out:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > MAX_UPLOAD:
                            raise HTTPException(413, 'Frame exceeds the 256 MiB limit.')
                        out.write(chunk)
                        digest.update(chunk)
                    out.flush()
                    os.fsync(out.fileno())
                if size == 0 or (claimed and not hmac.compare_digest(claimed.lower(), digest.hexdigest())):
                    raise HTTPException(422, 'Empty upload or checksum mismatch; retry original file.')
                item, created = hub.ingest(temp, device, frame_id, filename, digest.hexdigest(), session_id,
                                           captured_at, frame_type, raw_mode, capture_metadata)
                item.pop('path', None)
                item['session_id'] = session_id
                return JSONResponse(item, status_code=201 if created else 200)
            finally:
                temp.unlink(missing_ok=True)

    @app.get('/api/files/{relative:path}')
    def get_file(relative: str):
        base = (hub.root / 'sessions').resolve()
        path = (base / relative).resolve()
        if not path.is_relative_to(base) or not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            raise HTTPException(404, 'File not found')
        return FileResponse(path)

    @app.get('/api/export/{device}')
    def export(device: str):
        device_check(device)
        with hub.lock:
            if hub.busy or device not in hub.engines:
                raise HTTPException(409, 'Wait until a stack is available and processing is idle.')
            engine = hub.engines[device]
            if not hasattr(engine, 'export_linear'):
                raise HTTPException(400, 'Use the local stack download link.')
        path = engine.export_linear()
        return FileResponse(path, filename=f'{device}-linear.tiff')

    @app.get('/api/canon/detect')
    def detect(port: str | None = None):
        if port is not None and not re.fullmatch(r'usb:\d+,\d+', port):
            raise HTTPException(422, 'Invalid USB port')
        with hub.lock:
            if hub.checking_canon or hub.watcher.status()['running'] or hub.analysis['running'] or hub.alignment.running:
                raise HTTPException(409, 'Stop folder sync/research and wait for the current Canon probe.')
            hub.checking_canon = True
            hub.alignment.reset('Canon detection requested. After both devices connect, take a fresh reference pair.')
        try:
            return {'cameras': hub.canon.detect(port), 'status': hub.canon.status()}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(503, str(exc)) from exc
        finally:
            with hub.lock:
                hub.checking_canon = False

    @app.post('/api/canon/start')
    def canon_start(body: CaptureInput):
        with hub.lock:
            if hub.checking_canon or hub.watcher.status()['running'] or hub.analysis['running'] or hub.alignment.running:
                raise HTTPException(409, 'Stop folder sync/research before direct Canon capture.')
            if body.port and body.port != hub.canon.status().get('selected_port'):
                hub.alignment.reset('Canon port changed. Take a fresh reference pair.')
            sid = hub.document['session']['id']
            folder = hub.root / 'sessions' / sid / 'tether'
            try:
                hub.canon.start(folder, lambda p: hub.ingest_path(p, 'canon', sid),
                                interval_seconds=body.interval_seconds, frames=body.frames, port=body.port)
            except Exception as exc:
                raise HTTPException(409, str(exc)) from exc
        return hub.canon.status()

    @app.post('/api/canon/stop')
    def canon_stop():
        hub.canon.stop()
        return hub.canon.status()

    @app.post('/api/watch/start')
    def watch(body: WatchInput):
        device_check(body.device)
        path = Path(body.path).expanduser().resolve()
        if not path.is_dir() or path.is_relative_to(hub.root):
            raise HTTPException(422, 'Choose an existing download folder outside the Studio data directory.')
        with hub.lock:
            if hub.checking_canon or hub.canon.status()['running'] or hub.analysis['running'] or hub.alignment.running:
                raise HTTPException(409, 'Stop direct Canon capture/research before folder sync.')
            sid = hub.document['session']['id']
            try:
                hub.watcher.start(path, lambda p: hub.ingest_path(p, body.device, sid))
            except Exception as exc:
                raise HTTPException(409, str(exc)) from exc
        return hub.watcher.status()

    @app.post('/api/watch/stop')
    def watch_stop():
        hub.watcher.stop()
        return hub.watcher.status()

    @app.post('/api/demo')
    def demo():
        # Dedicated session keeps simulated images out of a real observation.
        hub.new_session('Demo — synthetic stars')
        import cv2
        import numpy as np
        import tifffile
        with hub.lock:
            sid = hub.document['session']['id']
            rng = np.random.default_rng(253)
            sky = np.zeros((384, 512, 3), dtype=np.float32)
            for _ in range(90):
                x, y = rng.integers(20, 364), rng.integers(20, 492)
                sky[x, y] = rng.uniform(.2, .9)
            sky = cv2.GaussianBlur(sky, (0, 0), 1)
            for device in ('iphone', 'canon'):
                for index in range(6):
                    shift = np.float32([[1, 0, index*.7], [0, 1, index*.4]])
                    image = cv2.warpAffine(sky, shift, (512, 384)) + .025
                    image += rng.normal(0, .006 if device == 'iphone' else .003, image.shape)
                    path = hub.root / 'incoming' / f'demo-{device}-{index}.tiff'
                    try:
                        tifffile.imwrite(path, np.clip(image, 0, 1).astype(np.float32), photometric='rgb')
                        hub.ingest_path(path, device, sid)
                    finally:
                        path.unlink(missing_ok=True)
        return {'ok': True, 'session_id': sid, 'frames': 12, 'synthetic': True}

    static = Path(__file__).parent / 'static'
    if static.exists():
        app.mount('/static', StaticFiles(directory=static), name='static')

        @app.get('/')
        def index():
            return FileResponse(static / 'index.html')

    return app

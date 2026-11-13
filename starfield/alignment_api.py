"""Connection-scoped reference-pair calibration and immutable result exports."""
from datetime import datetime, timezone
import time
import uuid
from typing import Literal

from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field


def stamp():
    return datetime.now(timezone.utc).isoformat()


class AlignmentContext(BaseModel):
    session_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,128}$')
    epoch: str = Field(pattern=r'^[a-f0-9]{32}$')


class AlignmentInput(AlignmentContext):
    canon_frame_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,128}$')
    iphone_frame_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,128}$')
    confirm_current_setup: Literal[True]
    max_side: int = Field(default=1536, ge=128, le=1536)


class AlignmentState:
    def __init__(self):
        self.running = False
        self.phone_expired = False
        self.canon_failed = False
        self.reset('New connection setup. Connect both devices, then take one fresh reference per device.')

    def reset(self, reason):
        self.epoch, self.since = uuid.uuid4().hex, stamp()
        self.value = {'state': 'required', 'message': reason}

    def observe(self, hub):
        hello = hub.phone_hello
        if hello and time.time()-hello['timestamp'] >= 75 and not self.phone_expired:
            self.phone_expired = True
            self.reset('Phone heartbeat expired. Reconnect and take a fresh reference pair.')
        failed = bool(hub.canon.status().get('error'))
        if failed and not self.canon_failed:
            self.reset('Canon reported an error. Verify the connection and take a fresh reference pair.')
        self.canon_failed = failed

    def references(self, hub, device):
        return [f for f in hub.document['frames'] if f['device'] == device
                and f.get('frame_type', 'light') == 'light' and f['status'] != 'excluded'
                and f['received_at'] >= self.since]

    def snapshot(self, hub):
        self.observe(hub)
        refs = {device: [{k: f.get(k) for k in ('id', 'filename', 'received_at', 'captured_at')}
                        for f in self.references(hub, device)[-100:]] for device in ('canon', 'iphone')}
        return {**self.value, 'running': self.running, 'epoch': self.epoch, 'since': self.since,
                'session_id': hub.document['session']['id'], 'references': refs}

    def check(self, hub, body):
        self.observe(hub)
        if body.session_id != hub.document['session']['id'] or body.epoch != self.epoch:
            raise HTTPException(409, 'The session or connection setup changed. Refresh and acquire a new reference pair.')


def install_alignment_routes(app, hub, atomic_json):
    @app.post('/api/alignment/reset')
    def reset(body: AlignmentContext):
        with hub.lock:
            hub.alignment.check(hub, body)
            hub.idle_required()
            hub.alignment.reset('New alignment requested. Keep both devices fixed and take a fresh reference pair.')
            return hub.alignment.snapshot(hub)

    @app.post('/api/alignment/run')
    def run(body: AlignmentInput):
        from .alignment import align_pair
        with hub.lock:
            hub.alignment.check(hub, body)
            hub.idle_required()
            references = {}
            for device in ('canon', 'iphone'):
                found = next((f for f in hub.alignment.references(hub, device)
                              if f['id'] == getattr(body, device+'_frame_id')), None)
                if found is None:
                    raise HTTPException(409, f'Choose a fresh {device} light frame received after this setup began.')
                references[device] = found.copy()
            run_id = uuid.uuid4().hex
            folder = hub.root / 'sessions' / body.session_id / 'alignment' / run_id
            hub.alignment.running = True
            hub.alignment.value = {'state': 'running', 'message': 'Matching stars and cropping the shared view…'}
        try:
            report = align_pair(hub.root/references['canon']['path'], hub.root/references['iphone']['path'],
                                folder, max_side=body.max_side)
            report.update(id=run_id, session_id=body.session_id, epoch=body.epoch, created_at=stamp(),
                          validity='Reference-pair geometry at creation only; current validity is reported by /api/state.',
                          operator_confirmed_current_setup=True,
                          references={d: {k: f.get(k) for k in ('id', 'sha256', 'filename', 'received_at', 'captured_at', 'capture_metadata')}
                                      for d, f in references.items()})
            base = f'/api/files/{body.session_id}/alignment/{run_id}'
            report['preview_urls'] = [f'{base}/{name}.png' for name in ('canon-aligned', 'iphone-aligned', 'overlay')]
            report['linear_urls'] = [f'{base}/{name}-aligned.tiff' for name in ('canon', 'iphone')]
            report['summary_url'] = f'/api/alignment/result/{body.session_id}/{run_id}'
            with hub.lock:
                hub.alignment.check(hub, body)  # Reconnect while computation was running invalidates it.
                atomic_json(folder/'alignment.json', report)
                result = {'state': 'complete', 'message': 'Reference pair aligned. Inspect the overlay before using the crop.', 'result': report}
                old = hub.document.get('alignment')
                hub.document['alignment'] = result
                try:
                    hub.save()
                except Exception:
                    if old is None:
                        hub.document.pop('alignment', None)
                    else:
                        hub.document['alignment'] = old
                    raise
                hub.alignment.value = result
                hub.log(f'Common-view reference calibration: {report["matched_stars"]} stars, RMS {report["fit_rms_px"]:.2f} working px.')
        except Exception as exc:
            with hub.lock:
                if hub.alignment.epoch == body.epoch:
                    hub.alignment.value = {'state': 'error', 'message': str(exc)}
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(422, f'Alignment failed: {exc}') from exc
        finally:
            with hub.lock:
                hub.alignment.running = False
        with hub.lock:
            return hub.alignment.snapshot(hub)

    @app.get('/api/alignment/result/{sid}/{run_id}')
    def result(sid: str, run_id: str):
        import re
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', sid) or not re.fullmatch(r'[a-f0-9]{32}', run_id):
            raise HTTPException(404, 'Alignment result not found')
        path = hub.root/'sessions'/sid/'alignment'/run_id/'alignment.json'
        if not path.is_file():
            raise HTTPException(404, 'Alignment result not found')
        return FileResponse(path, media_type='application/json', filename='alignment.json')

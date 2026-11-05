"""Optional authenticated compute service. Bind loopback and tunnel to the Mac.

Original accepted frames persist for replay after a worker restart. The live
algorithm is conventional; CUDA, when installed, accelerates accumulation only.
Alignment, decoding and background estimation continue to run on the CPU.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .processing import LiveStack

STREAM = re.compile(r'^[A-Za-z0-9_-]{1,96}$')
EXTENSIONS = {'.dng', '.cr3', '.cr2', '.nef', '.arw', '.raw', '.tif', '.tiff', '.png', '.jpg', '.jpeg'}


class WorkerStream:
    def __init__(self, directory: Path, max_side: int, backend: str):
        self.directory = directory
        self.frames = directory/'frames'
        self.frames.mkdir(parents=True, exist_ok=True)
        self.stack = LiveStack(directory/'output', max_side=max_side, backend=backend)
        self.digests: set[str] = set()
        self.result = None
        self.warning_file = directory/'restore-warnings.json'
        self.restore_warnings = json.loads(self.warning_file.read_text(encoding='utf-8')) if self.warning_file.exists() else []
        self.lock = threading.Lock()
        # Chronological content-addressed files make an interrupted response
        # retry safe and permit rebuilding after process/machine restarts.
        for original in sorted(self.frames.iterdir()):
            if original.is_file() and original.suffix.lower() in EXTENSIONS:
                result = self.stack.add_frame(original)
                if not result['accepted']:
                    quarantine = directory/'rejected-on-restore'
                    quarantine.mkdir(exist_ok=True)
                    os.replace(original, quarantine/original.name)
                    self.restore_warnings.append(f'Preserved but excluded {original.name}: {result.get("reason", "decode failed")}')
                    warning_temp = self.warning_file.with_suffix('.tmp')
                    warning_temp.write_text(json.dumps(self.restore_warnings), encoding='utf-8')
                    os.replace(warning_temp, self.warning_file)
                    continue
                with original.open('rb') as source:
                    self.digests.add(hashlib.file_digest(source, 'sha256').hexdigest())
                self.result = result

    def process(self, incoming: Path, digest: str) -> dict:
        with self.lock:
            if digest in self.digests:
                return {**self.serialize(self.result, duplicate=True), 'restore_warnings': self.restore_warnings}
            # Keep paths short enough for Windows field-worker installations.
            # Full digests are computed from bytes, never trusted from filenames.
            destination = self.frames/f'{time.time_ns():020d}_{digest[:16]}{incoming.suffix}'
            os.replace(incoming, destination)
            result = self.stack.add_frame(destination)
            if result['accepted']:
                self.digests.add(digest)
                self.result = result
            else:
                destination.unlink(missing_ok=True)
            return {**self.serialize(result, duplicate=False), 'restore_warnings': self.restore_warnings}

    @staticmethod
    def serialize(result: dict, duplicate: bool) -> dict:
        # Never expose server filesystem paths to callers.
        response = {key: value for key, value in result.items() if key not in {'preview', 'linear'}}
        response['duplicate'] = duplicate
        if result['accepted']:
            response['preview_png_base64'] = base64.b64encode(Path(result['preview']).read_bytes()).decode('ascii')
        return response


def create_app(token: str | None = None, data_dir: Path | None = None,
               max_side: int | None = None, backend: str | None = None,
               max_upload_bytes: int = 256*1024*1024, max_streams: int = 4) -> FastAPI:
    token = token or os.environ.get('STARFIELD_WORKER_TOKEN', '')
    if len(token) < 24:
        raise ValueError('Set STARFIELD_WORKER_TOKEN to a random token of at least 24 characters')
    data_dir = Path(data_dir or os.environ.get('STARFIELD_WORKER_DATA', './worker-data')).resolve()
    max_side = max_side or int(os.environ.get('STARFIELD_WORKER_MAX_SIDE', '2048'))
    backend = backend or os.environ.get('STARFIELD_WORKER_BACKEND', 'auto')
    data_dir.mkdir(parents=True, exist_ok=True)
    incoming_dir = data_dir/'incoming'
    incoming_dir.mkdir(exist_ok=True)
    if max_streams < 1:
        raise ValueError('max_streams must be positive')
    streams: OrderedDict[str, WorkerStream] = OrderedDict()
    streams_lock = threading.Lock()
    # Decode one full-resolution original at a time to bound peak memory.
    compute_lock = threading.Lock()
    app = FastAPI(title='Starfield optional compute worker', docs_url=None, redoc_url=None, openapi_url=None)

    def authenticate(request: Request):
        authorization = request.headers.get('authorization', '')
        if not hmac.compare_digest(authorization, 'Bearer '+token):
            raise HTTPException(401, 'Worker authentication required')

    def checked_stream(stream: str) -> str:
        if not STREAM.fullmatch(stream):
            raise HTTPException(422, 'Invalid stream identifier')
        return stream

    def get_stream(stream: str) -> WorkerStream:
        with streams_lock:
            if stream not in streams:
                if len(streams) >= max_streams:
                    # This executes under compute_lock, so the least-recently
                    # used state is idle. Original files remain for lazy replay.
                    streams.popitem(last=False)
                streams[stream] = WorkerStream(stream_directory(stream), max_side, backend)
            streams.move_to_end(stream)
            return streams[stream]

    def stream_directory(stream: str) -> Path:
        # Stable hashes avoid case-insensitive Windows path collisions and
        # reserved device names while stream IDs remain case sensitive.
        return data_dir/'streams'/hashlib.sha256(stream.encode('utf-8')).hexdigest()

    def process(stream: str, temporary: Path, digest: str):
        with compute_lock:
            try:
                state = get_stream(stream)
                result = state.process(temporary, digest)
                result['linear_endpoint'] = f'/v1/streams/{stream}/linear' if result['accepted'] else None
                result['stream'] = stream
                result['sha256'] = digest
                return result
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(409, f'Worker cannot restore/process this stream: {exc}') from exc

    @app.get('/v1/health', dependencies=[Depends(authenticate)])
    def health():
        return {'ok': True, 'max_side': max_side, 'backend_requested': backend,
                'max_upload_bytes': max_upload_bytes,
                'streams': {name: {'count': state.stack.count, 'backend': state.stack.backend,
                                   'restore_warnings': state.restore_warnings}
                            for name, state in streams.copy().items()},
                'cuda_scope': 'accumulation only; decode/alignment/background remain CPU'}

    @app.post('/v1/process', dependencies=[Depends(authenticate)])
    async def upload(request: Request, stream: str):
        checked_stream(stream)
        filename = request.headers.get('x-filename', '')
        suffix = Path(filename).suffix.lower()
        if not filename or '/' in filename or '\\' in filename or suffix not in EXTENSIONS:
            raise HTTPException(422, 'X-Filename must be a simple supported image filename')
        supplied_digest = request.headers.get('x-content-sha256')
        if supplied_digest is not None and not re.fullmatch('[a-f0-9]{64}', supplied_digest):
            raise HTTPException(422, 'Invalid SHA256 checksum')
        temporary = incoming_dir/f'{uuid.uuid4().hex}{suffix}'
        digest = hashlib.sha256()
        total = 0
        try:
            with temporary.open('wb') as output:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > max_upload_bytes:
                        raise HTTPException(413, 'Image exceeds worker upload limit')
                    output.write(chunk)
                    digest.update(chunk)
            if total == 0:
                raise HTTPException(422, 'Empty image')
            actual_digest = digest.hexdigest()
            if supplied_digest and not hmac.compare_digest(supplied_digest, actual_digest):
                raise HTTPException(422, 'Image checksum mismatch')
            return await run_in_threadpool(process, stream, temporary, actual_digest)
        finally:
            temporary.unlink(missing_ok=True)

    @app.get('/v1/streams/{stream}/linear', dependencies=[Depends(authenticate)])
    def linear(stream: str):
        checked_stream(stream)
        # Export only an existing artifact. No user-supplied disk paths.
        result = stream_directory(stream)/'output'/'stack-linear.tiff'
        if not result.is_file():
            raise HTTPException(404, 'No accepted frames in this stream')
        return FileResponse(result, media_type='image/tiff', filename=f'{stream}-linear.tiff')

    return app


def main():
    parser = argparse.ArgumentParser(description='Optional Starfield compute worker')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8766)
    options = parser.parse_args()
    import uvicorn
    uvicorn.run(create_app(), host=options.host, port=options.port)


if __name__ == '__main__':
    main()

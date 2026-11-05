"""Mac client for the optional authenticated worker over SSH/VPN/LAN.

Only a preview is downloaded per frame. The float TIFF is retrieved on export;
the Mac keeps its captured originals even if the worker cannot be reached.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx


class RemoteStack:
    def __init__(self, url: str, token: str, stream: str, output_dir: Path, timeout: float = 300):
        parsed = urlsplit(url)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Worker URL must be an http(s) address without embedded credentials')
        if parsed.query or parsed.fragment or parsed.path not in {'', '/'}:
            raise ValueError('Worker URL must contain only the server origin')
        if len(token) < 24:
            raise ValueError('Worker token must have at least 24 characters')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,96}', stream):
            raise ValueError('Invalid remote stream identifier')
        self.url = url.rstrip('/')
        self.token = token
        self.stream = stream
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.count = 0
        self.backend = 'remote'
        self._lock = threading.Lock()

    def health(self) -> dict:
        with httpx.Client(timeout=10, trust_env=False) as client:
            response = client.get(self.url+'/v1/health', headers={'Authorization': 'Bearer '+self.token})
            response.raise_for_status()
            return response.json()

    def add_frame(self, path: Path) -> dict:
        path = Path(path)
        with self._lock:
            try:
                with path.open('rb') as source:
                    digest = hashlib.file_digest(source, 'sha256').hexdigest()
                headers = {'Authorization': 'Bearer '+self.token, 'X-Filename': path.name,
                           'X-Content-SHA256': digest, 'Content-Type': 'application/octet-stream'}
                with httpx.Client(timeout=self.timeout, trust_env=False) as client, path.open('rb') as source:
                    response = client.post(self.url+'/v1/process', params={'stream': self.stream},
                                           headers=headers, content=source)
                    response.raise_for_status()
                    result = response.json()
                if result.get('stream') != self.stream or result.get('sha256') != digest:
                    raise ValueError('Worker response did not match this frame/stream')
                self.count = int(result['count'])
                if not result['accepted']:
                    return result
                preview = self.output_dir/'stack-preview.png'
                temporary = self.output_dir/'stack-preview.pending.png'
                temporary.write_bytes(base64.b64decode(result.pop('preview_png_base64'), validate=True))
                os.replace(temporary, preview)
                result.update(preview=str(preview.resolve()), linear=None,
                              remote_linear_url=self.url+f'/v1/streams/{self.stream}/linear',
                              compute_location='remote')
                return result
            except Exception as exc:
                return {'accepted': False, 'count': self.count, 'backend': 'remote',
                        'reason': f'Remote processing failed; original remains on Mac: {exc}'}

    def export_linear(self) -> str:
        with self._lock:
            target = self.output_dir/'stack-linear.tiff'
            temporary = self.output_dir/'stack-linear.pending.tiff'
            try:
                with httpx.Client(timeout=self.timeout, trust_env=False) as client:
                    with client.stream('GET', self.url+f'/v1/streams/{self.stream}/linear',
                                       headers={'Authorization': 'Bearer '+self.token}) as response:
                        response.raise_for_status()
                        with temporary.open('wb') as output:
                            size = 0
                            for block in response.iter_bytes():
                                size += len(block)
                                if size > 256*1024*1024:
                                    raise ValueError('Worker export exceeds expected maximum size')
                                output.write(block)
                os.replace(temporary, target)
                return str(target.resolve())
            finally:
                temporary.unlink(missing_ok=True)

"""Authenticated folder workbench; no camera control or phone app dependency."""
import threading
from typing import Literal
from urllib.parse import urlencode

from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import pairs


class FolderInput(BaseModel):
    folder: str = Field(min_length=1, max_length=4096)


class PhotoSelection(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    fingerprint: str = Field(pattern=r'^\d{1,15}:\d{1,25}$')


class PairInput(FolderInput):
    phone: PhotoSelection
    canon: PhotoSelection
    group_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,80}$')
    confirm_pair: Literal[True]
    max_side: int = Field(default=1536, ge=128, le=1536)


def install_pair_routes(app):
    build_lock = threading.Lock()

    @app.post('/api/pairs/scan')
    def scan(body: FolderInput):
        try:
            return pairs.scan_folder(body.folder)
        except (ValueError, OSError) as error:
            raise HTTPException(422, str(error)) from error

    @app.post('/api/pairs/build')
    def build(body: PairInput):
        if not build_lock.acquire(blocking=False):
            raise HTTPException(409, 'A pair is already being prepared. Wait before starting another.')
        try:
            result = pairs.build_pair(body.folder, body.phone.model_dump(), body.canon.model_dump(), body.group_id, body.max_side)
            def url(name):
                return '/api/pairs/file?'+urlencode({'folder':result['folder'], 'pair_id':result['id'], 'name':name})
            result['preview_urls'] = [url(name) for name in ('iphone-aligned.png', 'canon-aligned.png', 'overlay.png')]
            result['download_urls'] = {name:url(name) for name in sorted(pairs.ASSETS)}
            return result
        except (ValueError, OSError, RuntimeError) as error:
            raise HTTPException(422, f'Pair not saved: {error}') from error
        finally:
            build_lock.release()

    @app.get('/api/pairs/file')
    def file(folder: str, pair_id: str, name: str):
        try:
            path = pairs.pair_asset(folder, pair_id, name)
        except (ValueError, OSError) as error:
            raise HTTPException(404, 'Pair asset not found') from error
        return FileResponse(path, filename=name)

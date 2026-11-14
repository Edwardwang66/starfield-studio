"""One capture folder -> explicit, portable phone/Canon training candidates."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid

import numpy as np
from PIL import Image
from pillow_heif import register_heif_opener

from .alignment import align_pair
from .devices import IMAGE_SUFFIXES

register_heif_opener(thumbnails=False)
MAX_FILE = 256*1024*1024
MAX_FILES = 200
PAIR_ID = re.compile(r'^pair_[a-f0-9]{32}$')
ASSETS = {'input.tiff', 'target.tiff', 'valid_mask.png', 'iphone-aligned.png',
          'canon-aligned.png', 'overlay.png', 'pair.json', 'alignment.json'}


def capture_folder(value):
    folder = Path(value).expanduser().resolve()
    if not folder.is_dir() or folder == Path(folder.anchor):
        raise ValueError('Choose an existing capture folder, not a disk root.')
    return folder


def source_file(folder, name):
    if not name or len(name) > 240 or name in ('.', '..') or '/' in name or '\\' in name:
        raise ValueError('Select a filename directly inside the capture folder.')
    path = folder/name
    if path.is_symlink() or not path.is_file() or path.resolve().parent != folder:
        raise ValueError('Source file is missing or is a symbolic link. Scan the folder again.')
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError('Unsupported photo format.')
    if not 0 < path.stat().st_size <= MAX_FILE:
        raise ValueError('Photo must be nonempty and at most 256 MiB.')
    return path


def fingerprint(path):
    stat = path.stat()
    return f'{stat.st_size}:{stat.st_mtime_ns}'


def file_info(path):
    device = 'canon' if path.suffix.lower() in ('.cr3', '.cr2') else 'unknown'
    make, model, captured = '', '', None
    try:
        with Image.open(path) as image:
            if image.width * image.height > 80_000_000:
                raise Image.DecompressionBombError('Photo exceeds the 80 megapixel decode limit.')
            exif = image.getexif()
            make, model = str(exif.get(271, ''))[:100], str(exif.get(272, ''))[:100]
            captured = exif.get_ifd(34665).get(36867) or exif.get(306)
        if 'canon' in make.lower():
            device = 'canon'
        elif 'apple' in make.lower() and 'iphone' in model.lower():
            device = 'iphone'
    except Image.DecompressionBombError as error:
        raise ValueError('Photo exceeds the safe image dimensions; use an image of at most 80 megapixels.') from error
    except (OSError, ValueError, TypeError, SyntaxError, KeyError):
        pass  # Unsupported EXIF remains explicitly unclassified, never guessed by order.
    return {'name': path.name, 'device': device, 'make': make, 'model': model,
            'captured_at_exif': str(captured)[:100] if captured else None,
            'fingerprint': fingerprint(path), 'bytes': path.stat().st_size}


def scan_folder(value):
    folder = capture_folder(value)
    files, skipped = [], []
    for path in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        if len(files)+len(skipped) >= MAX_FILES:
            raise ValueError('Use a capture folder with at most 200 photos. Subfolders are not scanned.')
        try:
            files.append(file_info(source_file(folder, path.name)))
        except (ValueError, OSError) as error:
            skipped.append({'name':path.name, 'reason':str(error)})
    return {'folder':str(folder), 'files':files, 'skipped':skipped,
            'suggested_group_id':'capture_'+hashlib.sha256(str(folder).encode()).hexdigest()[:12]}


def copy_checked(folder, selection, destination, expected_device):
    path = source_file(folder, selection['name'])
    before = fingerprint(path)
    if before != selection['fingerprint']:
        raise ValueError(f'{path.name} changed since scanning. Wait for transfers, then scan again.')
    info = file_info(path)
    if info['device'] not in (expected_device, 'unknown'):
        raise ValueError(f'Selected {expected_device} photo belongs to {info["device"]}. Choose the correct phone/camera pair.')
    digest, total = hashlib.sha256(), 0
    with path.open('rb') as source, destination.open('xb') as target:
        while chunk := source.read(1024*1024):
            total += len(chunk)
            if total > MAX_FILE:
                raise ValueError('Photo grew beyond the 256 MiB limit during transfer.')
            target.write(chunk); digest.update(chunk)
        target.flush(); os.fsync(target.fileno())
    if fingerprint(path) != before or total != info['bytes']:
        raise ValueError(f'{path.name} changed during copying. Wait for transfer completion and rescan.')
    return {**info, 'sha256':digest.hexdigest(), 'path':'originals/'+destination.name}


def build_pair(value, phone, canon, group_id, max_side=1536):
    folder = capture_folder(value)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', group_id):
        raise ValueError('Capture group ID must use 1–80 letters, digits, underscores or hyphens.')
    if not 128 <= max_side <= 1536:
        raise ValueError('Working long edge must be 128–1536 pixels.')
    phone_path, canon_path = source_file(folder, phone['name']), source_file(folder, canon['name'])
    if phone_path.samefile(canon_path):
        raise ValueError('Choose two different photos for phone input and Canon target.')
    if shutil.disk_usage(folder).free < 2*1024**3:
        raise ValueError('Keep at least 2 GiB free in the capture folder drive before building a pair.')
    parent = folder/'training_pairs'
    if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
        raise ValueError('training_pairs must be a normal directory, not a file or symbolic link.')
    parent.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.building-', dir=parent)).resolve()
    pair_id = 'pair_'+uuid.uuid4().hex
    try:
        (stage/'originals').mkdir()
        phone_copy = stage/'originals'/('iphone'+phone_path.suffix.lower())
        canon_copy = stage/'originals'/('canon'+canon_path.suffix.lower())
        sources = {'iphone':copy_checked(folder, phone, phone_copy, 'iphone'),
                   'canon':copy_checked(folder, canon, canon_copy, 'canon')}
        if sources['iphone']['sha256'] == sources['canon']['sha256']:
            raise ValueError('The selected files contain identical bytes. Choose different device captures.')
        geometry = align_pair(canon_copy, phone_copy, stage, max_side=max_side)
        (stage/'iphone-aligned.tiff').rename(stage/'input.tiff')
        (stage/'canon-aligned.tiff').rename(stage/'target.tiff')
        h, w = geometry['output_height_width']
        Image.fromarray(np.full((h, w), 255, np.uint8)).save(stage/'valid_mask.png')
        record = {'schema_version':1, 'id':pair_id, 'group_id':group_id,
                  'created_at':datetime.now(timezone.utc).isoformat(),
                  'input':'input.tiff', 'target':'target.tiff', 'valid_mask':'valid_mask.png',
                  'sources':sources, 'geometry':'alignment.json', 'target_quality':'unreviewed_candidate',
                  'split':'unassigned', 'working_max_side':max_side,
                  'matched_stars':geometry['matched_stars'], 'fit_rms_px':geometry['fit_rms_px'],
                  'output_height_width':[h,w], 'photometrically_calibrated':False,
                  'notes':['Mask indicates valid geometric sampling only, not target quality.',
                           'TIFFs retain decoded values; previews are independently stretched and are not training tensors.',
                           'Review registration, target noise/blur and radiometric consistency before training.',
                           'Keep this capture group in one dataset split; do not randomly split its patches.',
                           'EXIF times are unverified device-clock values, not synchronized shutter times.']}
        for name, data in [('alignment.json', geometry), ('pair.json', record)]:
            with (stage/name).open('x', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
                stream.flush(); os.fsync(stream.fileno())
        final = parent/pair_id
        stage.rename(final)  # Publish only after every original and output is complete.
        return {**record, 'output_folder':str(final), 'folder':str(folder)}
    finally:
        if stage.exists() and not stage.is_symlink() and stage.parent == parent.resolve() and stage.name.startswith('.building-'):
            shutil.rmtree(stage)


def pair_asset(value, pair_id, name):
    folder = capture_folder(value)
    if not PAIR_ID.fullmatch(pair_id) or name not in ASSETS:
        raise ValueError('Unknown pair asset.')
    parent = folder/'training_pairs'
    pair = parent/pair_id
    path = pair/name
    if parent.is_symlink() or pair.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError('Pair asset not found.')
    if not (pair/'pair.json').is_file() or path.resolve().parent != pair.resolve():
        raise ValueError('Pair is incomplete or outside its output directory.')
    return path

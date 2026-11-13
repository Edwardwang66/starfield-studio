"""Bounded-memory temporal clipping with frozen registration and noise weights.

This is a classical noise control, not a trained denoiser or accuracy claim.
The frame noise estimates and transforms come from the original weighted stack.
"""
import shutil
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from .processing import decode_image


def clipped_stack(paths, accepted, *, max_side, shape, scratch_dir,
                  score_mask, clip_sigma=3., tile_rows=16):
    """Return clipped mean, per-channel support/rejections, and diagnostics.

    A single temporary disk file holds aligned RGB observations. Only one frame
    is decoded at a time, and temporal median/MAD arrays cover bounded row tiles.
    Invalid warp support never votes. Pixels with fewer than three valid frames
    use the original weighted mean without clipping (outside scoring interior).
    """
    if not np.isfinite(clip_sigma) or not 2 <= clip_sigma <= 8:
        raise ValueError('Clipping threshold must be 2–8 sigma')
    count = len(accepted)
    if count < 3:
        raise ValueError('At least three accepted frames are required for temporal clipping')
    if not isinstance(tile_rows, int) or not 1 <= tile_rows <= 32:
        raise ValueError('Row tile size must be 1–32')
    h, w, channels = shape
    if channels != 3 or score_mask.shape != (h, w) or not np.any(score_mask):
        raise ValueError('Invalid RGB shape or scoring mask')
    frame_bytes = h*w*3*np.dtype(np.float32).itemsize
    required = count*frame_bytes
    if shutil.disk_usage(scratch_dir).free < required + max(16*1024**2, required//10):
        raise OSError(f'Insufficient scratch disk space: need {required} bytes plus reserve')
    sigmas = np.asarray([item['noise_sigma_proxy'] for item in accepted], dtype=np.float64)
    if not np.isfinite(sigmas).all() or np.any(sigmas <= 0):
        raise ValueError('Invalid frozen frame noise estimate')
    frame_weights = np.minimum(1/sigmas**2, 1e10)[:, None, None, None]
    sigma_floor = sigmas[:, None, None, None]
    result = np.zeros(shape, np.float32)
    support = np.zeros(shape, np.uint16)
    rejected = np.zeros(shape, np.uint16)
    start = time.perf_counter()
    # TemporaryFile closes/unlinks exactly this file, including on any exception.
    with tempfile.TemporaryFile(dir=scratch_dir, prefix='noise-fusion-') as scratch:
        for item in accepted:
            observation, _ = decode_image(Path(paths[item['input_index']]), max_side)
            transform = np.asarray(item['alignment_transform'], dtype=np.float64)
            if observation.shape != shape or not np.isfinite(observation).all():
                raise ValueError('Accepted input changed shape or contains nonfinite values on second decode')
            if transform.shape != (2, 3) or not np.isfinite(transform).all():
                raise ValueError('Invalid frozen alignment transform')
            observation = cv2.warpAffine(observation, transform, (w, h))
            valid = cv2.warpAffine(np.ones((h, w), np.float32), transform, (w, h)) > .999
            if not np.isfinite(observation).all():
                raise ValueError('Nonfinite aligned observation')
            observation[~valid] = np.nan
            scratch.write(memoryview(np.ascontiguousarray(observation)).cast('B'))
        scratch.flush()
        for first in range(0, h, tile_rows):
            last = min(first+tile_rows, h)
            tile_shape = (last-first, w, 3)
            tile_bytes = (last-first)*w*3*4
            values = np.empty((count, *tile_shape), np.float32)
            for index in range(count):
                scratch.seek(index*frame_bytes + first*w*3*4)
                values[index] = np.frombuffer(scratch.read(tile_bytes), np.float32).reshape(tile_shape)
            valid = np.isfinite(values)
            available = valid.sum(axis=0)
            # Give entirely unsupported pixels a benign pilot; they retain zero
            # support and are excluded by the common geometric scoring mask.
            values[:, available == 0] = 0
            pilot = np.nanmedian(values, axis=0)
            deviation = np.abs(values-pilot)
            mad = 1.4826*np.nanmedian(deviation, axis=0)
            scale = np.maximum(mad[None, ...], sigma_floor)
            keep = valid & ((deviation <= clip_sigma*scale) | (available[None, ...] < 3))
            weights = frame_weights*keep
            numerator = (np.where(keep, values, 0)*weights).sum(axis=0)
            denominator = weights.sum(axis=0)
            result[first:last] = numerator/np.maximum(denominator, 1e-20)
            support[first:last] = keep.sum(axis=0)
            rejected[first:last] = (valid & ~keep).sum(axis=0)
    if not np.isfinite(result).all():
        raise ValueError('Nonfinite clipped stack')
    scored_rejections = int(rejected[score_mask].sum())
    scored_samples = int((support[score_mask].astype(np.uint64) + rejected[score_mask]).sum())
    report = {
        'status': 'available', 'reason': None, 'clip_sigma': float(clip_sigma),
        'threshold': float(clip_sigma), 'frames_used': count,
        'pilot': 'per-channel temporal median/MAD',
        'scale_floor': 'original per-frame grayscale noise sigma proxy; not calibrated channel noise',
        'weighting': 'original capped inverse-variance frame weights, renormalized after clipping',
        'rejected_sample_fraction': scored_rejections/scored_samples,
        'rejected_samples': scored_rejections, 'scored_samples': scored_samples,
        'sample_domain': 'RGB channel samples within the shared eroded geometric interior',
        'elapsed_seconds': time.perf_counter()-start,
        'scratch_bytes': required, 'tile_rows': tile_rows,
        'meaning': 'Temporal outlier-control diagnostic; no ground-truth denoising or faint-source accuracy claim.'}
    return result, support, rejected, report

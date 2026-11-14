"""Measured-data live stacking; camera and phone must use different instances.

This is a conventional live-preview pipeline, not the proposal's unvalidated
research method. RAWs are decoded scene-linearly; JPEG/PNG have an approximate
sRGB inverse transfer. Working resolution and resampling are explicitly logged.
"""
from __future__ import annotations

import math
import io
import os
import threading
from pathlib import Path

import cv2
import numpy as np
import tifffile
from PIL import Image, ImageOps, ImageCms
from pillow_heif import register_heif_opener

register_heif_opener(thumbnails=False)


MAX_DECODED_PIXELS = 80_000_000


def _check_dimensions(shape):
    if len(shape) < 2 or int(shape[0])*int(shape[1]) > MAX_DECODED_PIXELS:
        raise ValueError('Decoded image exceeds the 80 megapixel limit')


def _read_tiff(path: Path):
    with tifffile.TiffFile(path) as source:
        series = source.series[0]
        shape = series.shape
        _check_dimensions(shape)
        if len(shape) > 3 or (len(shape) == 3 and shape[-1] not in (3, 4)):
            raise ValueError('Only a single grayscale/RGB TIFF image is supported')
        return series.asarray()


def decode_image(path: Path, max_side: int = 2048) -> tuple[np.ndarray, dict]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {'.dng', '.cr3', '.cr2', '.nef', '.arw', '.raw'}:
        try:
            import rawpy
            with rawpy.imread(str(path)) as raw:
                _check_dimensions((raw.sizes.raw_height, raw.sizes.raw_width))
                image = raw.postprocess(gamma=(1, 1), no_auto_bright=True,
                                       use_camera_wb=True, output_bps=16)
            image = image.astype(np.float32) / 65535.0
            decode = 'LibRaw linear RGB; camera white balance'
        except Exception as exc:
            # A DNG's first RGB TIFF page can be an embedded rendered preview.
            # Do not silently substitute it for sensor data or ignore DNG
            # calibration tags. The capture service retains the original.
            raise ValueError(f'RAW/ProRAW decode failed; this file needs a supported LibRaw decoder. '
                             f'No embedded-preview fallback was used: {exc}') from exc
    elif suffix in {'.tif', '.tiff'}:
        image = _read_tiff(path)
        decode = 'TIFF values treated as linear; user must confirm input encoding'
    elif suffix in {'.png', '.jpg', '.jpeg', '.heic', '.heif'}:
        try:
            opened = Image.open(path)
        except Image.DecompressionBombError as error:
            raise ValueError('Decoded image exceeds the 80 megapixel limit') from error
        with opened as source:
            _check_dimensions((source.height, source.width))
            profile = source.info.get('icc_profile')
            source = ImageOps.exif_transpose(source).convert('RGB')
            if profile:
                try:
                    source = ImageCms.profileToProfile(source, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                                       ImageCms.createProfile('sRGB'), outputMode='RGB')
                except (OSError, ValueError, ImageCms.PyCMSError) as error:
                    raise ValueError('Cannot convert embedded color profile to sRGB; export a tagged sRGB copy.') from error
            image = np.asarray(source).astype(np.float32) / 255
        image = np.where(image <= .04045, image / 12.92, ((image + .055) / 1.055)**2.4)
        decode = 'approximate inverse sRGB; rendered input, not calibrated RAW'
        decode += '; embedded ICC converted to sRGB' if profile else '; no ICC profile: sRGB assumed'
        if suffix in {'.heic', '.heif'}:
            decode += '; primary 8-bit SDR decode; HDR gain map/auxiliary images not applied; original retained'
    else:
        raise ValueError(f'Unsupported image format: {suffix}')
    if image.ndim == 2:
        image = np.repeat(image[..., None], 3, axis=-1)
    if image.ndim != 3 or image.shape[-1] not in (3, 4):
        raise ValueError('Expected a 2-D grayscale or RGB image')
    image = image[..., :3]
    if np.issubdtype(image.dtype, np.integer):
        image = image.astype(np.float32) / np.iinfo(image.dtype).max
    image = np.asarray(image, dtype=np.float32)
    if image.shape[0] < 32 or image.shape[1] < 32 or not np.isfinite(image).all():
        raise ValueError('Image is too small or contains nonfinite values')
    original = list(image.shape[:2])
    scale = min(1., max_side / max(image.shape[:2]))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(image), {'decode': decode, 'original_height_width': original,
                                        'working_height_width': list(image.shape[:2]), 'scale': scale}


def remove_background(image: np.ndarray) -> tuple[np.ndarray, float]:
    """Robust low-order additive plane; deliberately avoids flexible nebulosity fits."""
    h, w = image.shape[:2]
    samples, values = [], []
    for ys in np.array_split(np.arange(h), 8):
        for xs in np.array_split(np.arange(w), 8):
            tile = image[ys[0]:ys[-1]+1, xs[0]:xs[-1]+1]
            samples.append([1., float(xs.mean())/w, float(ys.mean())/h])
            values.append(np.median(tile.reshape(-1, 3), axis=0))
    design = np.asarray(samples)
    values = np.asarray(values)
    keep = np.ones(len(values), dtype=bool)
    for _ in range(3):
        coefficients = np.linalg.lstsq(design[keep], values[keep], rcond=None)[0]
        residual = np.mean(np.abs(values - design @ coefficients), axis=1)
        median = np.median(residual)
        sigma = 1.4826 * np.median(np.abs(residual-median)) + 1e-6
        candidate = residual < median + 3*sigma
        if candidate.sum() >= 12:
            keep = candidate
    xx = np.arange(w, dtype=np.float32)[None, :, None]/w
    yy = np.arange(h, dtype=np.float32)[:, None, None]/h
    background = coefficients[0] + xx*coefficients[1] + yy*coefficients[2]
    corrected = (image-background).astype(np.float32)
    gray = corrected.mean(axis=2)
    differences = (gray[:, 1:]-gray[:, :-1]).ravel()
    sigma = max(1e-5, float(1.4826*np.median(np.abs(differences-np.median(differences)))/math.sqrt(2)))
    return corrected, sigma


def find_stars(gray: np.ndarray) -> np.ndarray:
    smooth = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), .8)
    median = float(np.median(smooth))
    noise = max(1e-6, float(1.4826*np.median(np.abs(smooth-median))))
    peaks = (smooth == cv2.dilate(smooth, np.ones((9,9), np.uint8))) & (smooth > median+6*noise)
    peaks[:6] = peaks[-6:] = False
    peaks[:, :6] = peaks[:, -6:] = False
    yy, xx = np.where(peaks)
    candidates = sorted(zip(xx, yy), key=lambda p: smooth[p[1], p[0]], reverse=True)[:150]
    points = []
    for x, y in candidates:
        patch = np.maximum(gray[y-3:y+4,x-3:x+4]-median, 0)
        mass = float(patch.sum())
        if mass <= 0:
            continue
        py, px = np.mgrid[y-3:y+4,x-3:x+4]
        points.append([float((px*patch).sum()/mass), float((py*patch).sum()/mass)])
    return np.asarray(points, dtype=np.float32).reshape(-1, 2)


def estimate_transform(reference: np.ndarray, current: np.ndarray,
                       reference_stars: np.ndarray, stars: np.ndarray) -> tuple[np.ndarray, dict]:
    shift, response = cv2.phaseCorrelate(reference, current)
    initial = stars - np.asarray(shift, dtype=np.float32)
    distances = np.linalg.norm(initial[:,None,:]-reference_stars[None,:,:],axis=2)
    nearest = distances.argmin(axis=1)
    pairs = []
    used = set()
    for index in np.argsort(distances.min(axis=1)):
        target = int(nearest[index])
        if distances[index, target] < 12 and target not in used:
            pairs.append((index,target));used.add(target)
    if len(pairs) < 4:
        raise ValueError('Fewer than four reliable star correspondences; frame rejected')
    src = np.array([stars[a] for a,b in pairs],dtype=np.float32)
    dst = np.array([reference_stars[b] for a,b in pairs],dtype=np.float32)
    transform, inliers = cv2.estimateAffinePartial2D(src,dst,method=cv2.RANSAC,
                                                    ransacReprojThreshold=1.8,maxIters=2000,
                                                    confidence=.995,refineIters=10)
    if transform is None or inliers is None or int(inliers.sum()) < 4:
        raise ValueError('Star geometry fit failed')
    scale = float(np.hypot(transform[0,0],transform[1,0]))
    rotation = math.degrees(math.atan2(transform[1,0],transform[0,0]))
    if not .97 < scale < 1.03 or abs(rotation) > 10:
        raise ValueError('Implausible scale or rotation; check lens and pointing')
    predicted = src @ transform[:,:2].T + transform[:,2]
    rms = float(np.sqrt(np.mean(np.sum((predicted-dst)[inliers.ravel()==1]**2,axis=1))))
    if rms > 1.5:
        raise ValueError('Registration residual too large')
    return transform, {'matched_stars':int(inliers.sum()),'registration_rms_px':rms,
                       'rotation_deg':rotation,'phase_response':float(response)}


def render_preview(image: np.ndarray) -> np.ndarray:
    low = np.percentile(image, .5, axis=(0,1))
    positive = np.maximum(image-low,0)
    high = max(float(np.percentile(positive,99.95)), 1e-5)
    scaled = np.arcsinh(positive/high*12)/np.arcsinh(12)
    return (np.clip(scaled,0,1)*255).astype(np.uint8)


class LiveStack:
    def __init__(self, output_dir: Path, max_side: int = 2048, backend: str = 'auto'):
        if not 128 <= max_side <= 4096:
            raise ValueError('max_side must be between 128 and 4096')
        if backend not in {'auto','cpu','cuda'}:
            raise ValueError('backend must be auto, cpu, or cuda')
        self.output_dir=Path(output_dir);self.output_dir.mkdir(parents=True,exist_ok=True)
        self.max_side=max_side;self.count=0;self._sum=None;self.weights=None
        self.reference=None;self.reference_stars=None;self._lock=threading.Lock()
        self.backend='cpu';self.torch=None
        if backend != 'cpu':
            try:
                import torch
                if torch.cuda.is_available():
                    self.torch=torch;self.backend='cuda'
            except ImportError:
                pass
        if backend=='cuda' and self.backend!='cuda':
            raise ValueError('CUDA requested but PyTorch CUDA is unavailable')

    def add_frame(self, path: Path) -> dict:
        with self._lock:
            try:
                return self._add_frame(Path(path))
            except Exception as exc:
                return {'accepted':False,'count':self.count,'reason':str(exc),'backend':self.backend}

    def _add_frame(self,path: Path) -> dict:
        image, info = decode_image(path,self.max_side)
        corrected, sigma = remove_background(image)
        gray=corrected.mean(axis=2).astype(np.float32)
        stars=find_stars(gray)
        if len(stars)<4:
            raise ValueError('Insufficient isolated stars; fewer than four detected')
        h,w=gray.shape
        metrics={'stars':len(stars),'noise_sigma':sigma,**info}
        if self.count:
            if gray.shape != self.reference.shape:
                raise ValueError('Image dimensions changed; start a new session/stream')
            transform,registration=estimate_transform(self.reference,gray,self.reference_stars,stars)
            aligned=cv2.warpAffine(corrected,transform,(w,h),flags=cv2.INTER_LINEAR,
                                    borderMode=cv2.BORDER_CONSTANT,borderValue=0)
            valid=cv2.warpAffine(np.ones((h,w),np.float32),transform,(w,h),flags=cv2.INTER_LINEAR)> .999
            if valid.mean()<.6:
                raise ValueError('Less than 60% image overlap')
            metrics.update(registration)
        else:
            aligned=corrected;valid=np.ones((h,w),bool)
            metrics.update(matched_stars=len(stars),registration_rms_px=0.,rotation_deg=0.)
        weight = valid.astype(np.float32) * min(1/sigma**2,1e10)
        if self.backend=='cuda':
            torch=self.torch
            new_weight=torch.from_numpy(weight).to('cuda')
            new_frame=torch.from_numpy(aligned).to('cuda')
            sums=new_frame*new_weight[...,None]
            totals=new_weight
            if self._sum is not None:
                sums=sums+self._sum;totals=totals+self._gpu_weights
            result=(sums/torch.clamp(totals[...,None],min=1e-12)).cpu().numpy()
        else:
            sums=aligned*weight[...,None]
            totals=weight
            if self._sum is not None:
                sums=sums+self._sum;totals=totals+self.weights
            result=sums/np.maximum(totals[...,None],1e-12)
        # Save first, then commit in-memory state: a failed decode/registration
        # must not mutate the previous valid stack. File names are server-owned.
        linear=self.output_dir/'stack-linear.tiff';preview=self.output_dir/'stack-preview.png'
        linear_tmp=self.output_dir/'stack-linear.pending.tiff'
        preview_tmp=self.output_dir/'stack-preview.pending.png'
        tifffile.imwrite(linear_tmp,result.astype(np.float32),photometric='rgb',metadata={
            'frames':self.count+1,'processing':'linear decode, robust background plane, star alignment, variance mean',
            'working_max_side':self.max_side,'backend':self.backend})
        Image.fromarray(render_preview(result)).save(preview_tmp)
        os.replace(linear_tmp,linear);os.replace(preview_tmp,preview)
        if self.count==0:
            self.reference=gray;self.reference_stars=stars
        self._sum=sums
        if self.backend=='cuda':
            self._gpu_weights=totals;self.weights=totals.cpu().numpy()
        else:
            self.weights=totals
        self.count+=1
        metrics['valid_fraction']=float(valid.mean())
        metrics['output_height_width']=[h,w]
        return {'accepted':True,'count':self.count,'preview':str(preview.resolve()),
                'linear':str(linear.resolve()),'metrics':metrics,'backend':self.backend}

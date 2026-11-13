"""Phone-only classical workbench. A reproducible diagnostic, not a trained model.

The live preview subtracts sky before stacking. This module reopens originals,
aligns with sky-subtracted guides, but stacks observations with sky retained.
Gaussian PSFs are declared user hypotheses, never fitted from Canon test images.
"""
from pathlib import Path
import json
import time

import cv2
import numpy as np
import tifffile
from PIL import Image

from .processing import decode_image, remove_background, find_stars, estimate_transform
from .benchmark.background import source_mask, tile_samples, evaluate, aperture_contrast
from .fusion import clipped_stack


def gaussian_psf(sigma):
    if not np.isfinite(sigma) or not .4 <= sigma <= 5:
        raise ValueError('PSF sigma must be 0.4–5 working pixels')
    radius = int(np.ceil(4*sigma))
    x = np.arange(-radius, radius+1, dtype=np.float32)
    kernel = np.exp(-(x[:, None]**2+x[None, :]**2)/(2*sigma*sigma))
    return kernel/kernel.sum()


def convolve(image, kernel):
    return cv2.filter2D(image, -1, kernel, borderType=cv2.BORDER_CONSTANT)


def background_rl(observation, background, kernel, iterations):
    """s <- s * H^T[y/(Hs+b)] / H^T[1]; positive observation offset recorded.

    Returned source is nonnegative by RL's model. Other subtraction products
    remain signed. No channel-wise clipping is used to fabricate positive data.
    """
    if observation.shape != background.shape or not np.isfinite(observation).all() or not np.isfinite(background).all():
        raise ValueError('Invalid observation/background')
    if not isinstance(iterations, int) or not 1 <= iterations <= 30:
        raise ValueError('RL iterations must be 1–30')
    if kernel.ndim != 2 or np.any(kernel < 0) or not np.isfinite(kernel).all() or not np.isclose(kernel.sum(), 1):
        raise ValueError('RL requires a normalized nonnegative PSF')
    offset = max(0., -float(min(observation.min(), background.min()))) + 1e-7
    y, b = observation+offset, background+offset
    source = np.maximum(observation-background, 1e-7).astype(np.float32)
    reverse = kernel[::-1, ::-1].copy()
    normalization = np.maximum(convolve(np.ones_like(y), reverse), 1e-7)
    for _ in range(iterations):
        predicted = convolve(source, kernel) + b
        source *= convolve(y/np.maximum(predicted, 1e-7), reverse)/normalization
    if not np.isfinite(source).all():
        raise ValueError('RL diverged; lower iteration count or revise PSF')
    return source, offset


def run_classical(paths, output, *, max_side=1024, iterations=10, psf_sigma=1.5, h0_sigma=.8, clip_sigma=3.):
    if not paths or len(paths) > 64 or not 128 <= max_side <= 1536:
        raise ValueError('Use 1–64 phone frames, working long edge 128–1536 px')
    if not np.isfinite(clip_sigma) or not 2 <= clip_sigma <= 8:
        raise ValueError('Clipping threshold must be 2–8 sigma')
    kernel, target_kernel = gaussian_psf(psf_sigma), gaussian_psf(h0_sigma)
    start = time.perf_counter()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    accepted, rejected = [], []
    ref, ref_stars, sums, weights, valid_all = None, None, None, None, None
    for input_index, path in enumerate(paths):
        try:
            observation, info = decode_image(Path(path), max_side)
            if not np.isfinite(observation).all():
                raise ValueError('Nonfinite input observation')
            guide, sigma = remove_background(observation)
            if not np.isfinite(sigma) or sigma <= 0:
                raise ValueError('Invalid frame noise estimate')
            gray = guide.mean(axis=2).astype(np.float32)
            stars = find_stars(gray)
            if len(paths) > 1 and len(stars) < 4:
                raise ValueError('Fewer than four reference/alignment stars in burst frame')
            h, w = gray.shape
            valid = np.ones((h, w), bool)
            transform = np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float32)
            registration = {'registration_rms_px': 0.}
            if ref is not None:
                if ref.shape != gray.shape or len(stars) < 4 or len(ref_stars) < 4:
                    raise ValueError('Shape mismatch or fewer than four alignment stars')
                transform, registration = estimate_transform(ref, gray, ref_stars, stars)
                observation = cv2.warpAffine(observation, transform, (w, h))
                valid = cv2.warpAffine(np.ones((h, w), np.float32), transform, (w, h)) > .999
                if np.mean(valid) < .6:
                    raise ValueError('Less than 60% valid overlap')
            weight = min(1/sigma**2, 1e10)*valid
            if sums is None:
                sums = observation*weight[..., None]
                weights = weight
                valid_all = valid
                ref, ref_stars = gray, stars
            else:
                sums += observation*weight[..., None]
                weights += weight
                valid_all &= valid
            accepted.append({'file': Path(path).name, 'input_index': input_index, **info, **registration,
                             'alignment_transform': transform.tolist(), 'noise_sigma_proxy': sigma})
        except Exception as error:
            rejected.append({'file': Path(path).name, 'input_index': input_index, 'reason': str(error)})
    if not accepted:
        raise ValueError('No usable phone frames: ' + json.dumps(rejected))
    stack = (sums/np.maximum(weights[..., None], 1e-20)).astype(np.float32)
    mask, positions = source_mask(stack)
    mask |= ~valid_all
    # Keep comparison and RL away from warping/PSF support boundaries.
    radius = max(10, kernel.shape[0]//2 + target_kernel.shape[0]//2 + 2)
    valid_score = cv2.erode(valid_all.astype(np.uint8), np.ones((2*radius+1, 2*radius+1), np.uint8),
                            borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    if valid_score.sum() < 1024:
        raise ValueError('Common interior is too small for a meaningful comparison')
    mask |= ~valid_score
    aperture_valid = cv2.erode(valid_score.astype(np.uint8), np.ones((21, 21), np.uint8),
                              borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    positions = np.asarray([(x, y) for x, y in positions if aperture_valid[y, x]], dtype=int).reshape(-1, 2)
    samples = tile_samples(stack, mask, grid=12)
    tifffile.imwrite(output/'shared-stack.tiff', stack, photometric='rgb')
    Image.fromarray(valid_score.astype('uint8')*255).save(output/'valid-mask.png')
    results, products = [], {}
    for method in ('none', 'plane', 'quadratic', 'rbf'):
        background, corrected, metrics = evaluate(stack, mask, positions, samples, method)
        # evaluate preserves a common sky pedestal for its own plots; science
        # products here explicitly subtract the fitted sky and keep negatives.
        signed = stack-background
        metrics['negative_pixel_fraction'] = float(np.any(signed < 0, axis=2)[valid_score].mean())
        metrics['metric_domain'] = 'signed sky-subtracted RGB; shared eroded interior; fixed masked background tiles'
        products[method+'-no-deblur'] = signed
        tifffile.imwrite(output/f'{method}-sky.tiff', background, photometric='rgb')
        tifffile.imwrite(output/f'{method}-signed.tiff', signed, photometric='rgb')
        results.append(metrics)
        if method == 'quadratic':
            quadratic_sky = background
            source, offset = background_rl(stack, background, kernel, iterations)
            products['quadratic-rl-h0'] = convolve(source, target_kernel)
            tifffile.imwrite(output/'quadratic-rl-h0.tiff', products['quadratic-rl-h0'], photometric='rgb')
    noise = {'status': 'unavailable', 'reason': 'At least three accepted frames are required for temporal clipping.',
             'clip_sigma': float(clip_sigma), 'threshold': float(clip_sigma),
             'frames_used': len(accepted), 'rejected_sample_fraction': None, 'elapsed_seconds': 0.}
    if len(accepted) >= 3:
        noise_start = time.perf_counter()
        try:
            clipped, support, rejections, noise = clipped_stack(
                paths, accepted, max_side=max_side, shape=stack.shape,
                scratch_dir=output, score_mask=valid_score, clip_sigma=clip_sigma)
        except (OSError, ValueError) as error:
            noise['reason'] = f'Noise comparison unavailable: {error}'
            noise['elapsed_seconds'] = time.perf_counter()-noise_start
        else:
            # Isolate fusion: reuse the original weighted mean's sky exactly.
            # Never fit a new background or RL model to the clipped alternative.
            signed = clipped-quadratic_sky
            products['noise-clipped-no-deblur'] = signed
            tifffile.imwrite(output/'noise-clipped-stack.tiff', clipped, photometric='rgb')
            tifffile.imwrite(output/'noise-clipped-signed.tiff', signed, photometric='rgb')
            tifffile.imwrite(output/'noise-sample-support.tiff', support, photometric='rgb')
            tifffile.imwrite(output/'noise-sample-rejections.tiff', rejections, photometric='rgb')
    noise['background'] = 'same quadratic-sky.tiff fitted only to the original weighted mean; no refit'
    noise['geometry'] = 'same accepted frame indices, saved transforms, source mask, tiles and eroded interior'
    noise['baseline_preview'] = 'quadratic-no-deblur.png'
    noise['comparison_preview'] = 'noise-clipped-no-deblur.png' if noise['status'] == 'available' else None
    # One display stretch for every panel. TIFF arrays never undergo stretching.
    base = products['quadratic-no-deblur'][valid_score]
    low = float(np.percentile(base, .5))
    high = max(float(np.percentile(base, 99.95))-low, 1e-6)
    names = []
    for name, product in products.items():
        view = np.arcsinh(np.maximum(product-low, 0)/high*10)/np.arcsinh(10)
        view[~valid_score] = 0
        Image.fromarray((np.clip(view, 0, 1)*255).astype('uint8')).save(output/(name+'.png'))
        names.append(name+'.png')
    summary = {'kind': 'phone-only-classical-diagnostic', 'accepted': accepted, 'rejected': rejected,
               'max_side': max_side, 'frames_used': len(accepted), 'iterations': iterations,
               'psf': {'kind': 'user-declared isotropic Gaussian, not a calibrated PSF',
                       'sigma_working_px': psf_sigma, 'h0_sigma_working_px': h0_sigma},
               'rl_positive_offset': offset, 'display': {'low': low, 'range': high, 'asinh': 10},
               'valid_area_mp': float(valid_score.sum()/1e6), 'background_metrics': results,
               'noise_comparison': noise,
               'elapsed_seconds': time.perf_counter()-start, 'previews': names,
               'limitations': ['Pilot, not a validated P0 benchmark: no sensor dark/flat calibration.',
                   'Fixed-exposure/ISO/focus within each input burst must be checked by operator.',
                   'JPEG inverse sRGB is approximate; no radiometric recovery claim.',
                   'RL PSF is a declared approximation; ringing and false stars require reference scoring.',
                   'No CNN/U-Net/GraXpert weights loaded. No reference catalog: recall/precision/FP are unavailable.',
                   'Background metrics are diagnostics, not evidence of camera parity.']}
    summary['limitations'].append('Temporal clipping can reject variable or misregistered sources; no denoising or faint-source accuracy claim.')
    before = aperture_contrast(products['quadratic-no-deblur'], positions)
    after = aperture_contrast(products['quadratic-rl-h0'], positions)
    usable = np.isfinite(before) & np.isfinite(after) & (before > 1e-7)
    changes = 100*(after[usable]-before[usable])/before[usable]
    summary['rl_contrast_diagnostic'] = {
        'candidate_count': int(usable.sum()),
        'median_change_pct': float(np.median(changes)) if changes.size else None,
        'abs_p95_change_pct': float(np.percentile(np.abs(changes), 95)) if changes.size else None,
        'meaning': 'Local aperture contrast relative to no-deblur, not calibrated flux or ground truth; h0 also changes aperture energy.'}
    (output/'run.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    return summary

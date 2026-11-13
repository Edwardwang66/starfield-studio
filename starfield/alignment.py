"""Cross-device reference geometry only; never mixes the reconstruction streams."""
from pathlib import Path
import math

import cv2
import numpy as np
import tifffile
from PIL import Image

from .processing import decode_image, remove_background, find_stars, render_preview


def unique_catalog(points):
    """Quantized plateaus can yield repeated centroids; count distinct sources only."""
    points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if not np.isfinite(points).all():
        raise ValueError('Star coordinates must be finite.')
    selected = []
    for point in points[:500]:
        if not selected or np.linalg.norm(np.asarray(selected)-point, axis=1).min() > 1.:
            selected.append(point)
    return np.asarray(selected, dtype=np.float64).reshape(-1, 2)


def fit_geometry(source, target, source_shape, target_shape):
    """Map Canon working pixel centers (x,y) to iPhone working pixel centers."""
    import astroalign
    source, target = unique_catalog(source), unique_catalog(target)
    if min(len(source), len(target)) < 8:
        raise ValueError('At least eight detected stars per image are required. Try a sharper/brighter reference pair.')
    try:
        _, (src, dst) = astroalign.find_transform(source, target, max_control_points=80)
    except (ValueError, TypeError, astroalign.MaxIterError) as exc:
        raise ValueError('No reliable common star pattern found. Check shared sky, focus and exposure; acquire a new pair.') from exc
    matrix, inliers = cv2.estimateAffinePartial2D(np.asarray(src), np.asarray(dst),
        method=cv2.RANSAC, ransacReprojThreshold=2., maxIters=3000, confidence=.999, refineIters=20)
    if matrix is None or inliers is None or inliers.sum() < 8:
        raise ValueError('Fewer than eight reliable matched stars; calibration rejected.')
    src, dst = np.asarray(src)[inliers.ravel().astype(bool)], np.asarray(dst)[inliers.ravel().astype(bool)]
    residual = np.linalg.norm(src @ matrix[:, :2].T + matrix[:, 2] - dst, axis=1)
    scale = float(np.hypot(*matrix[:, 0]))
    if not np.isfinite(matrix).all() or not .1 <= scale <= 10 or np.sqrt(np.mean(residual**2)) > 1.5:
        raise ValueError('Unreliable geometry or excessive registration error; calibration rejected.')
    # A line/compact star cluster cannot constrain the rest of the overlapping field.
    for points, shape in ((src, source_shape), (dst, target_shape)):
        area = cv2.contourArea(cv2.convexHull(points.astype(np.float32)))
        if area < .025 * shape[0] * shape[1]:
            raise ValueError('Matched stars cover too little of the image. Include a wider shared star pattern.')
    return matrix, {'method': 'astroalign triangles + RANSAC similarity',
        'matched_stars': len(src), 'fit_rms_px': float(np.sqrt(np.mean(residual**2))),
        'fit_max_px': float(residual.max()), 'scale': scale,
        'rotation_degrees': math.degrees(math.atan2(matrix[1, 0], matrix[0, 0])),
        'canon_matched_xy': src.tolist(), 'iphone_matched_xy': dst.tolist()}


def detect_catalog(image):
    """SEP local background handles gradients in rendered phone reference frames."""
    import sep
    gray = np.ascontiguousarray(image.mean(axis=2), dtype=np.float32)
    background = sep.Background(gray)
    sources = sep.extract(gray-background.back(), max(3*background.globalrms, 1e-7), minarea=3)
    sources.sort(order='flux')
    return np.array([[s['x'], s['y']] for s in sources[::-1]][:250], dtype=np.float64).reshape(-1, 2)


def fit_projective_geometry(source, target, source_shape, target_shape):
    """Triangle seed, mutual-nearest expansion, train-only RANSAC and withheld checks.

    Withheld residuals validate this candidate correspondence set, not an external
    astrometric catalog. Never lower the acceptance threshold to force a match.
    """
    import astroalign
    source, target = unique_catalog(source), unique_catalog(target)
    if min(len(source), len(target)) < 24:
        raise ValueError('Perspective alignment needs at least 24 detected stars per image.')
    candidates = []
    for count in (50, 100, 150):
        try:
            seed, _ = astroalign.find_transform(source, target, max_control_points=count)
        except (ValueError, TypeError, astroalign.MaxIterError):
            continue
        distance = np.linalg.norm(seed(source)[:, None]-target[None], axis=2)
        nearest = distance.argmin(axis=1)
        radius = min(30., .025*max(target_shape))
        indices = [i for i, j in enumerate(nearest) if distance[i, j] < radius and distance[:, j].argmin() == i]
        if len(indices) < 30:
            continue
        src, dst = source[indices], target[nearest[indices]]
        order = np.random.default_rng(253).permutation(len(src))
        verify, train = order[::3], np.delete(order, np.arange(0, len(order), 3))
        matrix, keep = cv2.findHomography(src[train], dst[train], cv2.RANSAC, 3., maxIters=4000, confidence=.999)
        if matrix is None or keep is None or keep.sum() < 12 or not np.isfinite(matrix).all():
            continue
        errors = np.linalg.norm(cv2.perspectiveTransform(src[None], matrix)[0]-dst, axis=1)
        checked = verify[errors[verify] <= 3.]
        fitted = train[keep.ravel().astype(bool)]
        if len(checked) < max(8, math.ceil(len(verify)*.5)) or np.sqrt(np.mean(errors[checked]**2)) > 2.:
            continue
        matched = np.concatenate([fitted, checked])
        if any(cv2.contourArea(cv2.convexHull(points[matched].astype(np.float32))) < .08*shape[0]*shape[1]
               for points, shape in ((src, source_shape), (dst, target_shape))):
            continue
        sh, sw = source_shape[:2]
        corners = np.array([[0., 0], [sw-1., 0], [sw-1., sh-1.], [0., sh-1.]])
        denominators = corners @ matrix[2, :2] + matrix[2, 2]
        if denominators.min() < .2 or denominators.max() > 5:
            continue
        projected = cv2.perspectiveTransform(corners[None], matrix)[0].astype(np.float32)
        area = cv2.contourArea(projected, oriented=True)
        if not cv2.isContourConvex(projected) or not .01*sh*sw < area < 100*sh*sw:
            continue
        candidates.append((matrix, {'method': 'astroalign seed + RANSAC projective + withheld-star checks',
            'matched_stars': len(matched), 'fit_rms_px': float(np.sqrt(np.mean(errors[fitted]**2))),
            'verification_stars': len(checked), 'verification_candidates': len(verify),
            'verification_rms_px': float(np.sqrt(np.mean(errors[checked]**2))),
            'canon_matched_xy': src[matched].tolist(), 'iphone_matched_xy': dst[matched].tolist()}))
    if not candidates:
        raise ValueError('Perspective alignment failed independent-star checks. Use more shared stars and a sharper reference pair.')
    return max(candidates, key=lambda item: (item[1]['matched_stars'], -item[1]['verification_rms_px']))


def common_crop(source_shape, target_shape, matrix, trusted_points=None):
    """Largest axis-aligned rectangle inside the bilinear support, with 2px guard."""
    h, w = target_shape[:2]
    warp = cv2.warpPerspective if matrix.shape == (3, 3) else cv2.warpAffine
    support = warp(np.ones(source_shape[:2], np.float32), matrix, (w, h),
                             flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    mask = cv2.erode((support > .9999).astype(np.uint8), np.ones((5, 5), np.uint8),
                     borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    if trusted_points is not None:
        trusted = np.zeros((h, w), np.uint8)
        hull = cv2.convexHull(np.asarray(trusted_points, np.float32)).round().astype(np.int32)
        cv2.fillConvexPoly(trusted, hull, 1)
        trusted = cv2.erode(trusted, np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
        mask &= trusted.astype(bool)
    heights = np.zeros(w + 1, dtype=int)
    best, box = 0, [0, 0, 0, 0]
    for y, row in enumerate(mask):
        heights[:w] = np.where(row, heights[:w] + 1, 0)
        stack = []
        for x in range(w + 1):
            start = x
            while stack and stack[-1][1] > heights[x]:
                left, height = stack.pop()
                area = (x-left)*height
                if area > best:
                    best, box = int(area), [left, int(y-height+1), x-left, int(height)]
                start = left
            if not stack or stack[-1][1] < heights[x]:
                stack.append((start, int(heights[x])))
    if min(box[2:]) < 32 or best < .08*h*w:
        raise ValueError('Insufficient usable overlap. Point both devices at more of the same sky.')
    return box, mask


def align_pair(canon_path, phone_path, output, max_side=1536):
    if not 128 <= max_side <= 1536:
        raise ValueError('Alignment working long edge must be 128–1536 pixels.')
    canon, canon_decode = decode_image(Path(canon_path), max_side)
    phone, phone_decode = decode_image(Path(phone_path), max_side)
    cs = find_stars(remove_background(canon)[0].mean(axis=2))
    ps = find_stars(remove_background(phone)[0].mean(axis=2))
    try:
        matrix, report = fit_geometry(cs, ps, canon.shape[:2], phone.shape[:2])
    except ValueError:
        matrix, report = fit_projective_geometry(detect_catalog(canon), detect_catalog(phone), canon.shape[:2], phone.shape[:2])
    # Only crop inside the sky region constrained by matched stars; no extrapolation.
    (x, y, w, h), mask = common_crop(canon.shape, phone.shape, matrix, report['iphone_matched_xy'])
    warp = cv2.warpPerspective if matrix.shape == (3, 3) else cv2.warpAffine
    warped = warp(canon, matrix, (phone.shape[1], phone.shape[0]), flags=cv2.INTER_LINEAR)
    cropped_canon, cropped_phone = warped[y:y+h, x:x+w], phone[y:y+h, x:x+w]
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    # Independent stretches deliberately aid setup only. Linear data stays untouched.
    previews = []
    for name, image in [('canon', cropped_canon), ('iphone', cropped_phone)]:
        tifffile.imwrite(output/f'{name}-aligned.tiff', image.astype(np.float32), photometric='rgb')
        preview = render_preview(image)
        Image.fromarray(preview).save(output/f'{name}-aligned.png')
        previews.append(preview)
    Image.fromarray(np.rint(.5*previews[0].astype(float)+.5*previews[1]).astype(np.uint8)).save(output/'overlay.png')
    report.update(canon_decode=canon_decode, iphone_decode=phone_decode,
        canon_to_iphone_working_matrix=matrix.tolist(), crop_xywh=[x, y, w, h],
        overlap_fraction=float(mask.mean()), retained_phone_fraction=float(w*h/(phone.shape[0]*phone.shape[1])),
        output_height_width=[h, w], photometrically_calibrated=False,
        interpolation='bilinear; phone working grid; no flux-area correction',
        preview_stretch='independent per-device stretches for geometric inspection only',
        limitations=['Similarity/projective geometry does not calibrate optical distortion; the crop stays inside the matched-star hull.',
                     'Residuals measure matched-star fit, not independent astrometric accuracy.',
                     'Reference pair only. Later exposures require fresh registration for sky rotation or pointing changes.',
                     'No shutter synchronization, flux calibration, PSF matching, or camera-parity score.'])
    return report

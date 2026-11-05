"""Classical additive background models in an explicitly declared image domain.

These routines do not reconstruct sensor RAW from processed photographs.
All methods use the same masked tile medians and held-out spatial tiles.
"""
from __future__ import annotations

import cv2
import numpy as np

METHODS = ('none', 'plane', 'quadratic', 'rbf')
LABELS = {'none': 'No correction', 'plane': 'Plane (degree 1)',
          'quadratic': 'Polynomial (degree 2)', 'rbf': 'Smooth thin-plate RBF'}


def luminance(image):
    return np.asarray(image) @ np.array([.2126, .7152, .0722])


def validate(image):
    if image.ndim != 3 or image.shape[2] != 3 or min(image.shape[:2]) < 32:
        raise ValueError('Expected RGB image at least 32 pixels per side')
    if not np.isfinite(image).all():
        raise ValueError('Nonfinite image samples')


def source_mask(image):
    """Mask high-frequency positive candidates; this is not a truth catalog."""
    validate(image)
    gray = luminance(image).astype(np.float32)
    residual = gray - cv2.GaussianBlur(gray, (0, 0), 3)
    # Local noise scale accommodates spatially varying processed-JPEG noise.
    center = cv2.GaussianBlur(residual, (0,0), 15)
    scatter = cv2.GaussianBlur(np.abs(residual-center), (0,0), 15)*1.2533
    floor = max(float(np.median(np.abs(residual-np.median(residual)))*1.4826), 1e-7)
    threshold = 4.5*np.maximum(scatter, floor)
    seeds = (residual-center > threshold) | (image.max(axis=2) >= .98)
    mask = cv2.dilate(seeds.astype(np.uint8), np.ones((11,11), np.uint8)).astype(bool)
    peaks = (residual == cv2.dilate(residual, np.ones((9,9), np.uint8))) & seeds
    yy, xx = np.where(peaks)
    positions = []
    for i in np.argsort(residual[yy,xx])[::-1]:
        x,y = int(xx[i]), int(yy[i])
        if min(x,y,gray.shape[1]-1-x,gray.shape[0]-1-y) < 12:
            continue
        if all((x-a)**2+(y-b)**2 > 24**2 for a,b in positions):
            positions.append((x,y))
        if len(positions) == 60:
            break
    return mask, np.asarray(positions, dtype=int).reshape(-1,2)


def tile_samples(image, mask, grid=16):
    validate(image)
    h,w = image.shape[:2]
    if mask.shape != (h,w) or not 4 <= grid <= 32:
        raise ValueError('Invalid mask shape or grid size')
    coords, values, train, indices = [], [], [], []
    for iy, ys in enumerate(np.array_split(np.arange(h), grid)):
        for ix, xs in enumerate(np.array_split(np.arange(w), grid)):
            yy,xx = np.meshgrid(ys,xs,indexing='ij')
            keep = ~mask[yy,xx]
            if keep.sum() < max(8, keep.size*.25):
                continue
            coords.append([np.median(xx[keep])/(w-1),np.median(yy[keep])/(h-1)])
            values.append(np.median(image[yy[keep],xx[keep]],axis=0))
            train.append((iy+2*ix)%5 != 0)
            indices.append((iy,ix))
    if sum(train) < 12 or len(train)-sum(train) < 3:
        raise ValueError('Insufficient unmasked training or held-out background tiles')
    return {'grid':np.asarray(grid),'coords':np.asarray(coords),'values':np.asarray(values),
            'train':np.asarray(train), 'indices':np.asarray(indices)}


def _design(xy, degree):
    x,y = xy.T
    columns = [np.ones(len(x)),x,y]
    if degree == 2:
        columns.extend([x*x,x*y,y*y])
    return np.column_stack(columns)


def _kernel(a,b):
    r2 = ((a[:,None,:]-b[None,:,:])**2).sum(axis=2)
    return .5*r2*np.log(np.maximum(r2,1e-30))


def fit_predict(samples, method, xy, smoothing=.05):
    """Fit uses training tiles only, including the identity pedestal."""
    if method not in METHODS or smoothing < 0:
        raise ValueError('Unknown method or invalid smoothing')
    train = samples['train']
    coords,values = samples['coords'][train],samples['values'][train]
    if method == 'none':
        return np.broadcast_to(np.median(values,axis=0),(len(xy),3)).copy()
    if method in ('plane','quadratic'):
        degree = 1 if method == 'plane' else 2
        design = _design(coords,degree)
        coefficients,_,rank,_ = np.linalg.lstsq(design,values,rcond=None)
        if rank < design.shape[1]:
            raise ValueError('Background samples do not constrain this polynomial')
        return _design(xy,degree) @ coefficients
    p = _design(coords,1)
    kernel = _kernel(coords,coords)+smoothing*np.eye(len(coords))
    system = np.block([[kernel,p],[p.T,np.zeros((3,3))]])
    coefficients = np.linalg.solve(system,np.vstack([values,np.zeros((3,3))]))
    out = np.empty((len(xy),3))
    for start in range(0,len(xy),8192):
        section = xy[start:start+8192]
        out[start:start+8192] = (_kernel(section,coords) @ coefficients[:-3]
                               + _design(section,1) @ coefficients[-3:])
    return out


def estimate(image, samples, method, smoothing=.05):
    h,w = image.shape[:2]
    yy,xx = np.mgrid[:h,:w]
    xy = np.column_stack([xx.ravel()/(w-1),yy.ravel()/(h-1)])
    return fit_predict(samples,method,xy,smoothing).reshape(h,w,3).astype(np.float32)


def aperture_contrast(image, positions, radius=3):
    """Local aperture minus annular median; signed image-domain contrast, not flux."""
    gray = luminance(image)
    yy,xx = np.mgrid[-10:11,-10:11]
    r2=xx*xx+yy*yy
    aperture=r2<=radius*radius
    annulus=(r2>=7*7)&(r2<=10*10)
    output=[]
    for x,y in positions:
        if x<10 or y<10 or x+10>=gray.shape[1] or y+10>=gray.shape[0]:
            output.append(np.nan)
            continue
        patch=gray[y-10:y+11,x-10:x+11]
        output.append(float((patch[aperture]-np.median(patch[annulus])).sum()))
    return np.asarray(output)


def evaluate(image, mask, positions, samples, method, smoothing=.05):
    background = estimate(image,samples,method,smoothing)
    pedestal = np.median(samples['values'][samples['train']],axis=0)
    # Preserve signed values and shared RGB pedestal. No per-method black point.
    corrected = image-background+pedestal
    hold = ~samples['train']
    prediction = fit_predict(samples,method,samples['coords'][hold],smoothing)
    residual = samples['values'][hold]-prediction
    luma_residual = luminance(residual)
    span=float(np.percentile(luma_residual,90)-np.percentile(luma_residual,10))
    base = aperture_contrast(image,positions)
    after = aperture_contrast(corrected,positions)
    usable = np.isfinite(base)&np.isfinite(after)&(base>1e-7)
    drift = (after[usable]-base[usable])/base[usable]*100
    gray = luminance(corrected).astype(np.float32)
    highpass = gray-cv2.GaussianBlur(gray,(0,0),1)
    vals=highpass[~mask]
    metrics={'method':method,'heldout_rmse':float(np.sqrt(np.mean(luma_residual**2))),
             'heldout_span_p90_p10':span,
             'highpass_mad':float(1.4826*np.median(np.abs(vals-np.median(vals)))),
             'candidate_contrast_median_change_pct':float(np.median(drift)) if len(drift) else None,
             'candidate_contrast_abs_p95_pct':float(np.percentile(np.abs(drift),95)) if len(drift) else None,
             'candidate_count':int(usable.sum()),
             'negative_pixel_fraction':float(np.any(corrected<0,axis=2).mean()),
             'mask_fraction':float(mask.mean())}
    return background,corrected,metrics

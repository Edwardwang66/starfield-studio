"""Small fixed controls, explicitly not an empirical phone completeness benchmark."""
import cv2
import numpy as np

from .background import METHODS, aperture_contrast, estimate, source_mask, tile_samples


def _stars(shape, positions, amplitudes, sigma=1.25):
    yy,xx=np.mgrid[:shape[0],:shape[1]]
    signal=np.zeros(shape[:2],np.float32)
    for (x,y),amplitude in zip(positions,amplitudes):
        signal+=amplitude*np.exp(-((xx-x)**2+(yy-y)**2)/(2*sigma*sigma))
    return np.repeat(signal[...,None],3,axis=2)


def synthetic_controls(smoothing=.05):
    rows=[]
    yy,xx=np.mgrid[:192,:192]/191
    positions=np.array([[35,35],[92,37],[150,40],[40,96],[99,98],[150,100],[35,152],[95,150],[152,154]])
    amplitudes=np.tile([.002,.006,.02],3)
    signal=_stars((192,192),positions,amplitudes)
    flux=aperture_contrast(signal,positions)
    for shape in ('plane','quadratic','broad_hump'):
        base=.025+.012*xx+.016*yy
        if shape=='quadratic':
            base+=.025*(xx-.5)**2-.016*(yy-.4)**2
        if shape=='broad_hump':
            base+=.025*np.exp(-((xx-.65)**2+(yy-.4)**2)/.06)
        truth=np.repeat(base[...,None],3,axis=2)
        for seed in range(3):
            rng=np.random.default_rng(20261105+seed)
            noise=rng.normal(0,.0004,truth.shape).astype(np.float32)
            # A correlated component tests more than independent white noise.
            noise+=cv2.GaussianBlur(rng.normal(0,.0004,truth.shape).astype(np.float32),(0,0),1)
            image=truth+signal+noise
            mask,_=source_mask(image)
            samples=tile_samples(image,mask,grid=12)
            for method in METHODS:
                bg=estimate(image,samples,method,smoothing)
                corrected=image-bg
                measured=aperture_contrast(corrected,positions)
                rows.append({'shape':shape,'seed':seed,'method':method,
                             'background_rmse':float(np.sqrt(np.mean((bg-truth)**2))),
                             'aperture_abs_error_median_pct':float(np.median(np.abs(measured-flux)/flux)*100)})
    return rows


def injection_controls(image,mask,image_id,smoothing=.05):
    """Paired incremental response to injected PSFs; not detection completeness.

    Fixed original-photo candidate mask is shared across each paired run.
    Injected faint sources are deliberately not supplied as masks to the fit.
    """
    scale=min(1.,512/max(image.shape[:2]))
    work=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA) if scale<1 else image.copy()
    fixedmask=cv2.resize(mask.astype(np.uint8),(work.shape[1],work.shape[0]),interpolation=cv2.INTER_NEAREST).astype(bool)
    h,w=work.shape[:2]
    rng=np.random.default_rng(718)
    positions=[]
    for _ in range(2000):
        x,y=int(rng.integers(14,w-14)),int(rng.integers(14,h-14))
        if fixedmask[y-12:y+13,x-12:x+13].any():
            continue
        if any((x-a)**2+(y-b)**2<28**2 for a,b in positions):
            continue
        positions.append((x,y))
        if len(positions)==24:
            break
    if len(positions)<3:
        return []
    positions=np.asarray(positions)
    gray=work.mean(axis=2)
    hp=gray-cv2.GaussianBlur(gray,(0,0),1)
    noise=max(float(np.median(np.abs(hp-np.median(hp)))*1.4826),1e-6)
    original_samples=tile_samples(work,fixedmask,grid=12)
    models={m:estimate(work,original_samples,m,smoothing) for m in METHODS}
    rows=[]
    for amplitude_factor in (2,5,12):
        injection=_stars(work.shape,positions,np.full(len(positions),noise*amplitude_factor))
        augmented=work+injection
        samples=tile_samples(augmented,fixedmask,grid=12)
        expected=aperture_contrast(injection,positions)
        for method in METHODS:
            bg=estimate(augmented,samples,method,smoothing)
            # Paired subtraction cancels existing stars/background/noise.
            delta=(augmented-bg)-(work-models[method])
            observed=aperture_contrast(delta,positions)
            ratio=observed/expected
            rows.append({'image_id':image_id,'method':method,'amplitude_over_mad':amplitude_factor,
                         'injected_sources':len(positions),'working_width':w,'working_height':h,
                         'median_increment_recovered_pct':float(np.median(ratio)*100),
                         'p05_increment_recovered_pct':float(np.percentile(ratio,5)*100)})
    return rows

"""Starlet (isotropic undecimated B3-spline wavelet) denoising with multiresolution support.

Standard astronomical denoiser (Starck & Murtagh): keep wavelet coefficients that are
significant against the noise at each scale, drop the rest. Point sources are significant
over several scales, so stars and their flux survive while the background noise is removed.
Needs white noise, i.e. data that was not interpolated (the Canon 2x2 superpixel decode).
"""
import numpy as np
from scipy.ndimage import convolve1d

B3 = np.array([1, 4, 6, 4, 1], np.float64) / 16.0
# std of starlet coefficients per scale for unit-variance white Gaussian noise
NOISE_RATIO = np.array([0.8908, 0.2007, 0.0856, 0.0413, 0.0205, 0.0103, 0.0052])


def starlet(img, J):
    c = img.astype(np.float64)
    planes = []
    for j in range(J):
        k = np.zeros(4 * 2 ** j + 1)
        k[::2 ** j] = B3
        s = convolve1d(convolve1d(c, k, axis=0, mode='reflect'), k, axis=1, mode='reflect')
        planes.append(c - s)
        c = s
    return planes, c


def support(lum, J=5, k=(4.0, 3.0, 3.0, 3.0, 3.0, 3.0)):
    """Multiresolution support from the luminance: significant & positive coefficients."""
    w, _ = starlet(lum, J)
    sigma = 1.4826 * np.median(np.abs(w[0] - np.median(w[0]))) / NOISE_RATIO[0]
    sup = []
    for j in range(J):
        sup.append(np.abs(w[j]) > k[j] * sigma * NOISE_RATIO[j])
    return sup, sigma


def denoise(rgb, J=5, k=(4.0, 3.0, 3.0, 3.0, 3.0, 3.0)):
    """Positive-support starlet denoising, single pass (variant chosen on Canon test crops:
    cleanest background, no ringing/patches, ~0.96 median star-flux retention).
    Support is computed on the luminance and shared by all channels (keeps star colour,
    removes chroma noise). A finest-scale coefficient is kept only if scale 2 is also
    significant within 1 px (real stars span >= 2 scales; single-pixel spikes do not)."""
    from scipy.ndimage import binary_dilation
    lum = rgb.mean(axis=2)
    w, _ = starlet(lum, J)
    sigma = 1.4826 * np.median(np.abs(w[0] - np.median(w[0]))) / NOISE_RATIO[0]
    sup = [w[j] > k[j] * sigma * NOISE_RATIO[j] for j in range(J)]
    sup[0] &= binary_dilation(sup[1], iterations=1)
    del w
    out = np.empty(rgb.shape, np.float32)
    for ch in range(rgb.shape[2]):
        wc, coarse = starlet(rgb[..., ch], J)
        out[..., ch] = coarse + sum(np.where(sup[j], wc[j], 0.0) for j in range(J))
    return out, {'method': 'starlet B3 a-trous, positive multiresolution support (luminance), single pass',
                 'noise_sigma_lum': float(sigma), 'support_fraction_per_scale': [float(m.mean()) for m in sup],
                 'scales': J, 'k_sigma': list(k[:J])}

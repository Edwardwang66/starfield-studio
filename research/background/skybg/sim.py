"""Simulated star fields with a known background (experiment A) and known gradients (experiment B).

Background shape families (normalised to peak-to-peak 1):
  linear   - plane in a random direction
  bowl     - random quadratic (exactly representable by the quadratic model)
  horizon  - exponential glow rising toward one edge (scale height 0.15-0.5 frame)
  dome     - Lorentzian light dome centred anywhere within 1.5 frames
  grf      - smooth random field (sum of low-frequency Fourier modes, wavelength >= 0.4 frame)
Noise and PSF are set to the measured iPhone values (sky ~7.5e-4, white sigma ~3e-5, blotchy correlated part,
Moffat FWHM 5.4 px).
"""
import numpy as np, cv2

FAMILIES = ["linear", "bowl", "horizon", "dome", "grf"]


def shape(kind, H, W, rng):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    a = W / H
    u = (x / W * 2 - 1) * a      # aspect-correct coordinates, v in [-1, 1]
    v = y / H * 2 - 1
    th = rng.uniform(0, 2 * np.pi)
    if kind == "linear":
        s = np.cos(th) * u + np.sin(th) * v
    elif kind == "bowl":
        c = rng.normal(size=5)
        s = c[0] * u * u + c[1] * u * v + c[2] * v * v + 0.3 * (c[3] * u + c[4] * v)
    elif kind == "horizon":
        d = np.cos(th) * u + np.sin(th) * v
        d = (d - d.min()) / (d.max() - d.min())
        s = np.exp(d / rng.uniform(0.15, 0.5))
    elif kind == "dome":
        cx, cy = rng.uniform(-1.5 * a, 1.5 * a), rng.uniform(-1.5, 1.5)
        w = rng.uniform(0.4, 1.5)
        s = 1.0 / (1.0 + ((u - cx) ** 2 + (v - cy) ** 2) / w ** 2)
    elif kind == "grf":
        s = np.zeros_like(u)
        for _ in range(6):
            k = rng.uniform(0.5, 2.5) * np.pi / 2          # wavelength 0.8-4 half-frames
            phi = rng.uniform(0, 2 * np.pi); ang = rng.uniform(0, np.pi)
            s += rng.normal() * np.cos(k * (np.cos(ang) * u + np.sin(ang) * v) + phi)
    else:
        raise ValueError(kind)
    s = s - s.min()
    return (s / s.max()).astype(np.float32)


def moffat_stamp(F, dx, dy, fwhm=5.4, beta=3.0, R=12):
    alpha = fwhm / (2 * np.sqrt(2 ** (1 / beta) - 1))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
    p = (1 + ((xx - dx) ** 2 + (yy - dy) ** 2) / alpha ** 2) ** (-beta)
    return (F * p / p.sum()).astype(np.float32)


def star_field(H, W, rng, n=2500, fmin=3e-4, fmax=3.0, slope=0.8, fwhm=5.4):
    """Returns (stars image, catalogue array [y, x, F]). N(>F) ~ F^-slope."""
    U = rng.uniform(size=n)
    F = fmin * (1 - U * (1 - (fmin / fmax) ** slope)) ** (-1 / slope)
    ys = rng.uniform(0, H, n); xs = rng.uniform(0, W, n)
    img = np.zeros((H, W), np.float32)
    for y, x, f in zip(ys, xs, F):
        R = 12 if f < 0.01 else (25 if f < 0.2 else 40)
        iy, ix = int(round(y)), int(round(x))
        st = moffat_stamp(f, x - ix, y - iy, fwhm=fwhm, R=R)
        y0, y1 = iy - R, iy + R + 1; x0, x1 = ix - R, ix + R + 1
        sy0, sx0 = max(0, -y0), max(0, -x0)
        sy1 = st.shape[0] - max(0, y1 - H); sx1 = st.shape[1] - max(0, x1 - W)
        img[max(0, y0):min(H, y1), max(0, x0):min(W, x1)] += st[sy0:sy1, sx0:sx1]
    return img, np.stack([ys, xs, F], 1)


def noise(H, W, rng, white=3.0e-5, corr=2.0e-5, corr_sigma=4.0):
    n = rng.normal(0, white, (H, W)).astype(np.float32)
    c = cv2.GaussianBlur(rng.normal(size=(H, W)).astype(np.float32), (0, 0), corr_sigma)
    return n + c / c.std() * corr


def sim_case(i, H=1600, W=2400, level=7.5e-4):
    """Case i of experiment A. Family cycles through FAMILIES; amplitude p-p 20-80 % of sky level."""
    rng = np.random.default_rng(1000 + i)
    kind = FAMILIES[i % len(FAMILIES)]
    amp = rng.uniform(0.2, 0.8)
    s = shape(kind, H, W, rng)
    Btrue = (level * (1 + amp * (s - s.mean()))).astype(np.float32)
    stars, cat = star_field(H, W, rng)
    I = Btrue + stars + noise(H, W, rng)
    return dict(I=I, Btrue=Btrue, stars=stars, cat=cat, kind=kind, amp=amp)

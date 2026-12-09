"""GraXpert stellar deconvolution (model deconv-stellar 1.0.0, frozen weights), re-implemented line by line from the
official graxpert/deconvolution.py (GraXpert 3.2.0a3) so it can run on the GPU through ONNX Runtime DirectML.
Checked against the official command-line output on a 512 x 512 crop (see README)."""
import os
from pathlib import Path

import numpy as np
import onnxruntime as ort

# copy of GraXpert's deconvolution-stars-ai-models/1.0.0/model.onnx kept in the project (see models/.../LICENSE.html)
MODEL = Path(os.environ.get("SYSEVAL_GXDEC_MODEL",
                            Path(__file__).resolve().parents[1] / "models" / "deconv-stellar-1.0.0" / "model.onnx"))
# DirectML adapter: on this laptop 0 = AMD Radeon integrated GPU, 1 = NVIDIA GeForce RTX 2060 (checked with
# nvidia-smi: one 512 x 512 tile takes ~4.6 s on 1 and ~124 s on 0 while the CPU is clock-limited).
DML_DEVICE = int(os.environ.get("SYSEVAL_DML_DEVICE", "1"))
_SESSION = None


def session():
    """A session on the NVIDIA GPU. It holds ~2.4 GB of the 6 GB, so deconvolve() opens and closes it inside the
    cross-process lock instead of every worker keeping one alive."""
    global _SESSION
    if _SESSION is None:
        prov = [("DmlExecutionProvider", {"device_id": DML_DEVICE}), "CPUExecutionProvider"] \
            if "DmlExecutionProvider" in ort.get_available_providers() else ["CPUExecutionProvider"]
        _SESSION = ort.InferenceSession(str(MODEL), ort.SessionOptions(), providers=prov)
    return _SESSION


def close_session():
    global _SESSION
    _SESSION = None
    import gc
    gc.collect()


_LOCK = Path(__file__).resolve().parents[1] / "out" / ".gpu_lock"


class gpu_lock:
    """Cross-process lock (atomic mkdir): only one worker runs DirectML inference at a time (6 GB GPU)."""
    def __enter__(self):
        import time
        _LOCK.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                os.mkdir(_LOCK)
                return self
            except FileExistsError:
                if time.time() - os.path.getmtime(_LOCK) > 1800:      # stale lock from a killed process
                    try:
                        os.rmdir(_LOCK)
                    except OSError:
                        pass
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            os.rmdir(_LOCK)
        except OSError:
            pass


def deconvolve(image, strength=0.5, psfsize=5.4, **kw):
    with gpu_lock():
        try:
            return _deconvolve(image, strength, psfsize, **kw)
        finally:
            close_session()                    # free the GPU memory before the next worker takes the lock


def _deconvolve(image, strength=0.5, psfsize=5.4, batch_size=4, window_size=512, stride=448):
    """image: HxWxC float32 in [0, 1] (linear). Returns the deconvolved image, same shape, clipped to [0, 1]."""
    strength = 0.95 * strength
    psf = float(np.clip((psfsize / 2.355 - 1.5) / 3.0, 0.05, 0.95))
    if batch_size >= 4 and image.shape[-1] == 3:
        batch_size = batch_size // 4
    num_colors = image.shape[-1]
    H, W, _ = image.shape
    offset = int((window_size - stride) / 2)
    h, w, _ = image.shape
    ith, itw = int(h / stride) + 1, int(w / stride) + 1
    dh, dw = ith * stride - h, itw * stride - w
    image = np.concatenate((image, image[(h - dh):, :, :]), axis=0)
    image = np.concatenate((image, image[:, (w - dw):, :]), axis=1)
    h, w, _ = image.shape
    image = np.concatenate((image, image[(h - offset):, :, :]), axis=0)
    image = np.concatenate((image[:offset, :, :], image), axis=0)
    image = np.concatenate((image, image[:, (w - offset):, :]), axis=1)
    image = np.concatenate((image[:, :offset, :], image), axis=1)
    output = image.copy()
    sess = session()
    for b in range(0, ith * itw + batch_size, batch_size):
        tiles, params, idxs = [], [], []
        for t_idx in range(batch_size):
            index = b + t_idx
            i, j = index % ith, index // ith
            if i >= ith or j >= itw:
                break
            x, y = stride * i, stride * j
            tile = image[x:x + window_size, y:y + window_size, :]
            _min = np.min(tile, axis=(0, 1))
            tile = np.log(tile - _min + 1e-5)
            _mean, _std = tile.mean().astype(np.float32), tile.std().astype(np.float32)
            tiles.append((tile - _mean) / _std * 0.1)
            params.append([_mean, _std, _min])
            idxs.append((i, j))
        if not tiles:
            continue
        inp = np.moveaxis(np.array(tiles), -1, 1)
        inp = np.reshape(inp, [inp.shape[0] * num_colors, 1, window_size, window_size]).astype(np.float32)
        n = inp.shape[0]
        conds = np.concatenate([np.full((n, 1), psf, np.float32), np.full((n, 1), strength, np.float32)], -1)
        out = np.array(sess.run(None, {"gen_input_image": inp, "params": conds})[0])
        out = inp - out
        out = np.reshape(out, [out.shape[0] // num_colors, num_colors, window_size, window_size])
        out = np.moveaxis(out, 1, -1)
        for k, (i, j) in enumerate(idxs):
            t = np.exp(out[k] * params[k][1] / 0.1 + params[k][0]) + params[k][2] - 1e-5
            x, y = stride * i, stride * j
            output[x + offset:stride * (i + 1) + offset, y + offset:stride * (j + 1) + offset, :] = \
                t[offset:offset + stride, offset:offset + stride, :]
    output = output[offset:H + offset, offset:W + offset, :]
    return np.clip(output, 0.0, 1.0).astype(np.float32)

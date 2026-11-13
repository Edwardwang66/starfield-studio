import numpy as np
import pytest
import tifffile
import cv2

from starfield.fusion import clipped_stack


def burst(tmp_path, frames, sigmas=None):
    paths, accepted = [], []
    sigmas = sigmas or [.001] * len(frames)
    for index, (frame, sigma) in enumerate(zip(frames, sigmas)):
        directory = tmp_path / str(index)
        directory.mkdir()
        path = directory / 'same-name.tiff'
        tifffile.imwrite(path, frame, photometric='rgb')
        paths.append(path)
        accepted.append({'input_index': index, 'file': path.name,
                         'noise_sigma_proxy': sigma,
                         'alignment_transform': [[1, 0, 0], [0, 1, 0]]})
    return paths, accepted


def test_clip_rejects_transients_retains_persistent_faint_signed_signal(tmp_path):
    rng = np.random.default_rng(17)
    truth = np.full((48, 48, 3), -.02, np.float32)
    truth[20:23, 20:23] += .004
    frames = [truth + rng.normal(0, .001, truth.shape).astype('float32') for _ in range(9)]
    frames[0][12, 12] += .8
    paths, accepted = burst(tmp_path, frames)
    result, support, rejected, report = clipped_stack(
        paths, accepted, max_side=128, shape=truth.shape, scratch_dir=tmp_path,
        score_mask=np.ones(truth.shape[:2], bool), clip_sigma=3, tile_rows=7)
    assert np.max(np.abs(result[12, 12] - truth[12, 12])) < .002
    assert np.all(rejected[12, 12] >= 1)
    assert np.all(support[12, 12] <= 8)
    assert abs(result[20:23, 20:23].mean() - truth[20:23, 20:23].mean()) < .0005
    assert result.min() < 0
    assert 0 < report['rejected_sample_fraction'] < .1
    assert report['pilot'] == 'per-channel temporal median/MAD'
    assert not list(tmp_path.glob('noise-fusion-*'))


def test_no_clipping_retains_original_inverse_variance_weights(tmp_path):
    frames = [np.full((32, 32, 3), value, np.float32) for value in [-.002, 0., .002]]
    sigmas = [.01, .02, .03]
    paths, accepted = burst(tmp_path, frames, sigmas)
    result, support, rejected, _ = clipped_stack(
        paths, accepted, max_side=128, shape=frames[0].shape, scratch_dir=tmp_path,
        score_mask=np.ones((32, 32), bool), clip_sigma=3)
    expected = np.average([-.002, 0., .002], weights=1/np.square(sigmas))
    np.testing.assert_allclose(result, expected, atol=1e-9)
    assert np.all(support == 3) and not rejected.any()


def test_insufficient_disk_refuses_before_decoding(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import starfield.fusion as fusion
    monkeypatch.setattr(fusion.shutil, 'disk_usage', lambda _: SimpleNamespace(free=0))
    accepted = [{'noise_sigma_proxy': .001}] * 3
    with pytest.raises(OSError, match='scratch disk'):
        clipped_stack([], accepted, max_side=128, shape=(32, 32, 3), scratch_dir=tmp_path,
                      score_mask=np.ones((32, 32), bool), clip_sigma=3)


def test_saved_transforms_and_edge_support_exclude_warp_padding(tmp_path):
    truth = np.broadcast_to(np.linspace(-.02, .02, 48, dtype=np.float32)[None, :, None],
                            (32, 48, 3)).copy()
    shifts = [0, 2, -2]
    frames = [cv2.warpAffine(truth, np.float32([[1, 0, shift], [0, 1, 0]]), (48, 32))
              for shift in shifts]
    paths, accepted = burst(tmp_path, frames, [.01]*3)
    for item, shift in zip(accepted, shifts):
        item['alignment_transform'][0][2] = -shift
    score = np.zeros((32, 48), bool)
    score[:, 8:-8] = True
    result, support, rejections, _ = clipped_stack(
        paths, accepted, max_side=128, shape=truth.shape, scratch_dir=tmp_path,
        score_mask=score, clip_sigma=3)
    np.testing.assert_allclose(result, truth, atol=1e-9)
    assert np.all(support[score] == 3)
    assert np.all(support[:, :2] == 2) and np.all(support[:, -2:] == 2)
    assert not rejections.any()


def test_invalid_second_pass_cleans_up_scratch_file(tmp_path):
    frames = [np.full((32, 32, 3), .04, np.float32) for _ in range(3)]
    frames[1][10, 10] = np.nan
    paths, accepted = burst(tmp_path, frames)
    with pytest.raises(ValueError, match='nonfinite'):
        clipped_stack(paths, accepted, max_side=128, shape=frames[0].shape, scratch_dir=tmp_path,
                      score_mask=np.ones((32, 32), bool), clip_sigma=3)
    assert not list(tmp_path.glob('noise-fusion-*'))


@pytest.mark.parametrize('threshold', [float('nan'), float('inf'), 1.9, 8.1])
def test_clip_threshold_validation(tmp_path, threshold):
    with pytest.raises(ValueError, match='2.*8'):
        clipped_stack([], [{}]*3, max_side=128, shape=(32, 32, 3), scratch_dir=tmp_path,
                      score_mask=np.ones((32, 32), bool), clip_sigma=threshold)

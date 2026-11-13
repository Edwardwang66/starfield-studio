import json
import numpy as np
import pytest
import tifffile
import cv2

from starfield.research import background_rl, gaussian_psf, convolve, run_classical


def test_background_rl_retains_model_and_improves_known_blurred_source():
    source = np.zeros((96, 96, 3), np.float32)
    source[48, 48] = 1
    h = gaussian_psf(1.6)
    sky = np.ones_like(source)*.025
    y = convolve(source, h) + sky
    recovered, offset = background_rl(y, sky, h, 20)
    assert np.isfinite(recovered).all() and recovered.min() >= 0
    assert recovered[48, 48, 0] > (y-sky)[48, 48, 0]
    # Early-stopped RL with an additive sky is not exactly flux preserving.
    # Test its forward model fit, not a scientifically unjustified 3% promise.
    before = np.mean((convolve(y-sky, h)+sky-y)**2)
    after = np.mean((convolve(recovered, h)+sky-y)**2)
    assert after < before/2
    assert offset > 0
    with pytest.raises(ValueError):
        background_rl(y, sky, h, 0)


def test_signed_inputs_receive_common_recorded_offset():
    y = np.full((48, 48, 3), -.01, np.float32)
    sky = np.full_like(y, -.02)
    result, offset = background_rl(y, sky, gaussian_psf(1), 2)
    assert offset >= .02 and np.isfinite(result).all()


def test_research_run_exports_real_arrays_common_stretch_and_failures(tmp_path):
    rng = np.random.default_rng(32)
    image = np.ones((160, 160, 3), np.float32)*.05
    image += np.linspace(0, .04, 160)[None, :, None]
    for x, y in [(30, 30), (70, 80), (120, 40), (35, 120), (110, 120)]:
        image[y, x] += .8
    image = convolve(image, gaussian_psf(.8))
    image += rng.normal(0, .001, image.shape).astype('float32')
    path = tmp_path/'phone.tiff'
    tifffile.imwrite(path, image, photometric='rgb')
    result = run_classical([path, tmp_path/'missing.tiff'], tmp_path/'run', max_side=160, iterations=4)
    assert result['frames_used'] == 1 and len(result['rejected']) == 1
    assert len(result['previews']) == 5
    assert result['background_metrics'][2]['heldout_rmse'] < result['background_metrics'][0]['heldout_rmse']
    signed = tifffile.imread(tmp_path/'run/quadratic-signed.tiff')
    assert signed.min() < 0
    from PIL import Image
    valid = np.asarray(Image.open(tmp_path/'run/valid-mask.png')) > 0
    assert result['background_metrics'][2]['negative_pixel_fraction'] == float(np.any(signed < 0, axis=2)[valid].mean())
    assert json.loads((tmp_path/'run/run.json').read_text())['kind'] == 'phone-only-classical-diagnostic'
    assert 'recall' not in result


def test_limits_reject_empty_run_and_excessive_memory(tmp_path):
    with pytest.raises(ValueError):
        run_classical([], tmp_path/'empty')
    with pytest.raises(ValueError):
        run_classical(['a']*65, tmp_path/'large')


def test_bad_first_frame_does_not_poison_burst_registration(tmp_path):
    stars = np.zeros((192, 192, 3), np.float32)
    for x, y in [(35, 35), (75, 90), (135, 40), (40, 140), (130, 130), (80, 45)]:
        stars[y, x] = .8
    stars = convolve(stars, gaussian_psf(1))
    blank = tmp_path/'blank.tiff'
    first, second = tmp_path/'first.tiff', tmp_path/'second.tiff'
    tifffile.imwrite(blank, np.full_like(stars, .04), photometric='rgb')
    tifffile.imwrite(first, stars+.04, photometric='rgb')
    shifted = cv2.warpAffine(stars, np.float32([[1, 0, 2], [0, 1, -1]]), (192, 192))
    tifffile.imwrite(second, shifted+.04, photometric='rgb')
    result = run_classical([blank, first, second], tmp_path/'burst', max_side=192, iterations=2)
    assert result['frames_used'] == 2, result
    assert result['rejected'][0]['file'] == 'blank.tiff'
    transform = np.asarray(result['accepted'][1]['alignment_transform'])
    np.testing.assert_allclose(transform[:, 2], [-2, 1], atol=.1)

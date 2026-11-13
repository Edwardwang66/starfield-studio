import cv2
import numpy as np
import pytest
import tifffile

from starfield.alignment import fit_geometry, common_crop, align_pair, fit_projective_geometry


def catalogs():
    source = np.random.default_rng(51).uniform([35, 35], [400, 300], (45, 2))
    a = .91
    matrix = np.array([[.65*np.cos(a), -.65*np.sin(a), 265],
                       [.65*np.sin(a), .65*np.cos(a), 30]])
    target = source @ matrix[:, :2].T + matrix[:, 2]
    return source, target, matrix


def test_cross_device_rotation_scale_and_translation():
    source, target, truth = catalogs()
    # Different ordering and non-shared stars are normal across devices.
    matrix, report = fit_geometry(np.vstack([source, [[10, 20], [420, 350]]]),
                                  target[::-1], (400, 450), (450, 500))
    assert np.allclose(matrix, truth, atol=.15)
    assert report['matched_stars'] >= 35
    assert report['fit_rms_px'] < .1


def test_duplicate_plateau_centroids_do_not_inflate_matched_star_count():
    source, target, truth = catalogs()
    matrix, report = fit_geometry(np.repeat(source, 3, axis=0), np.repeat(target, 2, axis=0),
                                  (400, 450), (450, 500))
    assert np.allclose(matrix, truth, atol=.15)
    assert 8 <= report['matched_stars'] <= len(source)
    with pytest.raises(ValueError, match='eight'):
        fit_geometry(np.repeat(source[:4], 10, axis=0), np.repeat(target[:4], 10, axis=0),
                     (400, 450), (450, 500))


def test_common_crop_contains_only_supported_pixels():
    _, _, matrix = catalogs()
    crop, mask = common_crop((400, 450), (450, 500), matrix)
    x, y, w, h = crop
    assert w > 50 and h > 50
    assert mask[y:y+h, x:x+w].all()
    # Bounding-box cropping alone includes invalid rotated corners.
    yy, xx = np.where(mask)
    assert not mask[yy.min():yy.max()+1, xx.min():xx.max()+1].all()


def test_projective_fit_checks_stars_not_used_to_fit():
    source = np.random.default_rng(11).uniform([20, 20], [800, 600], (150, 2))
    truth = np.array([[1.05, -.12, 25], [.1, 1., 20], [.00006, -.00005, 1.]])
    target = cv2.perspectiveTransform(source[None], truth)[0]
    matrix, report = fit_projective_geometry(source, target, (650, 850), (750, 950))
    assert report['verification_stars'] >= 8
    # Subpixel neighbors in the dense random catalog can be ambiguous: test
    # actual geometry against known truth, not exact source identity or zero RMS.
    assert report['verification_rms_px'] < .5
    assert np.max(np.linalg.norm(cv2.perspectiveTransform(source[None], matrix)[0]-target, axis=1)) < .5
    crop, mask = common_crop((650, 850), (750, 950), matrix)
    x, y, w, h = crop
    assert mask[y:y+h, x:x+w].all()


def test_reject_weak_degenerate_and_unrelated_catalogs():
    s, t, _ = catalogs()
    with pytest.raises(ValueError, match='eight'):
        fit_geometry(s[:4], t[:4], (400, 450), (450, 500))
    line = np.column_stack([np.arange(30)*8+20, np.full(30, 100)])
    with pytest.raises(ValueError):
        fit_geometry(line, line, (400, 450), (400, 450))
    with pytest.raises(ValueError):
        fit_geometry(s, np.random.default_rng(9).uniform(0, 400, (40, 2)), (400, 450), (450, 500))
    with pytest.raises(ValueError, match='overlap'):
        common_crop((400, 450), (450, 500), np.array([[1., 0, 2000], [0, 1., 2000]]))


def test_pair_exports_preserve_inputs_and_share_dimensions(tmp_path):
    rng = np.random.default_rng(7)
    image = np.full((400, 450, 3), .015, dtype=np.float32)
    for x, y in rng.uniform([20, 20], [430, 380], (70, 2)).astype(int):
        image[y, x] = rng.uniform(.3, 1)
    image = cv2.GaussianBlur(image, (0, 0), .9)
    matrix = cv2.getRotationMatrix2D((225, 200), 25, .8)
    phone = cv2.warpAffine(image, matrix, (450, 400))
    a, b = tmp_path/'canon.tiff', tmp_path/'phone.tiff'
    tifffile.imwrite(a, image, photometric='rgb'); tifffile.imwrite(b, phone, photometric='rgb')
    before = (a.read_bytes(), b.read_bytes())
    report = align_pair(a, b, tmp_path/'out', max_side=512)
    assert report['matched_stars'] >= 8
    assert report['photometrically_calibrated'] is False
    ca = tifffile.imread(tmp_path/'out'/'canon-aligned.tiff')
    ph = tifffile.imread(tmp_path/'out'/'iphone-aligned.tiff')
    assert ca.shape == ph.shape and min(ca.shape[:2]) >= 32
    assert (a.read_bytes(), b.read_bytes()) == before

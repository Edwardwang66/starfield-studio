import numpy as np
import pytest

from starfield.benchmark.background import estimate, source_mask, tile_samples, aperture_contrast


def field(size=160):
    y, x = np.mgrid[:size, :size] / (size - 1)
    bg = .03 + .025*x + .015*y
    star = .14*np.exp(-((x-.43)**2+(y-.51)**2)/(2*.012**2))
    return np.repeat((bg+star)[..., None], 3, axis=2), np.repeat(bg[..., None], 3, axis=2)


@pytest.mark.parametrize('method', ['plane', 'quadratic', 'rbf'])
def test_recovers_gradient_without_removing_compact_source(method):
    image, truth = field()
    mask, _ = source_mask(image)
    samples = tile_samples(image, mask, grid=10)
    model = estimate(image, samples, method)
    # Would fail if fitting sources rather than background or applying wrong coordinates.
    assert np.sqrt(np.mean((model-truth)**2)) < .0015
    corrected = image-model
    assert corrected.max() > .12


@pytest.mark.parametrize('method', ['none', 'plane', 'quadratic', 'rbf'])
def test_constant_image_remains_finite_and_model_constant(method):
    image = np.full((80, 96, 3), .025, np.float32)
    samples = tile_samples(image, np.zeros(image.shape[:2], bool), grid=8)
    model = estimate(image, samples, method)
    assert np.max(np.abs(model-.025)) < 1e-5


def test_holdout_values_cannot_leak_into_model():
    image, _ = field()
    mask, _ = source_mask(image)
    samples = tile_samples(image, mask, grid=10)
    modified = {k: v.copy() for k, v in samples.items()}
    modified['values'][~modified['train']] += 100
    for method in ['none', 'plane', 'quadratic', 'rbf']:
        assert np.allclose(estimate(image, samples, method), estimate(image, modified, method))


def test_masked_and_invalid_images_do_not_silently_produce_results():
    with pytest.raises(ValueError):
        tile_samples(np.ones((64,64,3)), np.ones((64,64), bool), grid=8)
    image, _ = field()
    image[10,10,0] = np.nan
    with pytest.raises(ValueError):
        source_mask(image)


def test_local_aperture_contrast_ignores_constant_pedestal():
    image, _ = field()
    positions = np.array([[68,81]])
    before = aperture_contrast(image, positions)
    after = aperture_contrast(image-.08, positions)
    assert before[0] > 0
    assert np.allclose(before, after, atol=1e-6)


def test_profile_plot_preserves_grid_when_edge_tiles_are_masked(tmp_path):
    pytest.importorskip('matplotlib')
    from starfield.benchmark.background import evaluate, METHODS
    from starfield.benchmark.figures import image_figures
    image,_=field(128)
    mask=np.zeros((128,128),bool)
    mask[96:]=True;mask[:,96:]=True
    samples=tile_samples(image,mask,grid=8)
    positions=np.empty((0,2),int)
    results={}
    for method in METHODS:
        bg,corrected,metrics=evaluate(image,mask,positions,samples,method)
        results[method]={'background':bg,'corrected':corrected,'metrics':metrics}
    image_figures(tmp_path,{'id':'masked_edges'},image,mask,positions,samples,results)
    assert (tmp_path/'profiles.png').stat().st_size>1000

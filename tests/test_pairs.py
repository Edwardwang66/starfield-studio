import hashlib
from pathlib import Path
import numpy as np
from PIL import Image
import pytest
import tifffile

from starfield.pairs import scan_folder, build_pair
from starfield.processing import decode_image


def photo(path, make, model, value=40):
    exif = Image.Exif(); exif[271] = make; exif[272] = model
    Image.fromarray(np.full((80, 100, 3), value, np.uint8)).save(path, exif=exif)


def fake_alignment(canon, phone, output, max_side):
    output.mkdir(parents=True, exist_ok=True)
    for name in ['canon', 'iphone']:
        tifffile.imwrite(output/f'{name}-aligned.tiff', np.full((40, 50, 3), .1, np.float32), photometric='rgb')
        Image.new('RGB', (50, 40)).save(output/f'{name}-aligned.png')
    Image.new('RGB', (50, 40)).save(output/'overlay.png')
    return {'output_height_width':[40, 50], 'matched_stars':12, 'fit_rms_px':.2,
            'photometrically_calibrated':False}


def selection(root):
    photo(root/'camera.jpg', 'Canon', 'EOS R5 Mark II')
    photo(root/'phone.jpg', 'Apple', 'iPhone', 60)
    report = scan_folder(root)
    return {f['name']:f for f in report['files']}


def test_scan_uses_exif_not_transfer_order_and_preserves_unknowns(tmp_path):
    files = selection(tmp_path)
    assert files['camera.jpg']['device'] == 'canon'
    assert files['phone.jpg']['device'] == 'iphone'
    photo(tmp_path/'other.jpg', '', '')
    (tmp_path/'not-a-photo.txt').write_text('ignore')
    report = scan_folder(tmp_path)
    assert len(report['files']) == 3
    assert next(f for f in report['files'] if f['name']=='other.jpg')['device'] == 'unknown'


def test_native_heic_is_classified_and_decoded_as_rendered_not_raw(tmp_path):
    from pillow_heif import register_heif_opener
    register_heif_opener(thumbnails=False)
    path = tmp_path/'phone.heic'
    photo(path, 'Apple', 'iPhone', 70)
    assert scan_folder(tmp_path)['files'][0]['device'] == 'iphone'
    image, info = decode_image(path, 128)
    assert image.shape == (80, 100, 3) and np.isfinite(image).all()
    assert '8-bit' in info['decode'] and 'rendered' in info['decode']
    assert 'gain map' in info['decode']


def test_pair_contains_copies_aligned_arrays_mask_and_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.pairs.align_pair', fake_alignment)
    files = selection(tmp_path)
    before = {name:(tmp_path/name).read_bytes() for name in files}
    report = build_pair(tmp_path, files['phone.jpg'], files['camera.jpg'], 'night1', 512)
    output = Path(report['output_folder'])
    assert output.parent == tmp_path/'training_pairs'
    assert tifffile.imread(output/'input.tiff').shape == tifffile.imread(output/'target.tiff').shape
    assert np.asarray(Image.open(output/'valid_mask.png')).min() == 255
    assert report['target_quality'] == 'unreviewed_candidate'
    for device, name in [('iphone','phone.jpg'),('canon','camera.jpg')]:
        assert (output/'originals'/f'{device}.jpg').read_bytes() == before[name]
        assert report['sources'][device]['sha256'] == hashlib.sha256(before[name]).hexdigest()
        assert (tmp_path/name).read_bytes() == before[name]
    assert (output/'pair.json').is_file() and (output/'alignment.json').is_file()


def test_changed_source_wrong_device_and_traversal_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr('starfield.pairs.align_pair', fake_alignment)
    files = selection(tmp_path)
    with pytest.raises(ValueError, match='phone'):
        build_pair(tmp_path, files['camera.jpg'], files['phone.jpg'], 'night1', 512)
    with pytest.raises(ValueError):
        build_pair(tmp_path, {**files['phone.jpg'], 'name':'../escape.jpg'}, files['camera.jpg'], 'night1', 512)
    photo(tmp_path/'phone.jpg', 'Apple', 'iPhone', 120)
    with pytest.raises(ValueError, match='changed'):
        build_pair(tmp_path, files['phone.jpg'], files['camera.jpg'], 'night1', 512)


def test_alignment_failure_does_not_publish_training_pair(tmp_path, monkeypatch):
    files = selection(tmp_path)
    def fail(*args, **kwargs): raise ValueError('Unrelated sky')
    monkeypatch.setattr('starfield.pairs.align_pair', fail)
    with pytest.raises(ValueError, match='Unrelated sky'):
        build_pair(tmp_path, files['phone.jpg'], files['camera.jpg'], 'night1', 512)
    assert not list((tmp_path/'training_pairs').glob('pair_*'))
    assert (tmp_path/'phone.jpg').is_file()


def test_real_registration_exports_a_shared_training_grid(tmp_path):
    import cv2
    rng = np.random.default_rng(7)
    image = np.full((400, 450, 3), .015, dtype=np.float32)
    for x, y in rng.uniform([20, 20], [430, 380], (70, 2)).astype(int):
        image[y, x] = rng.uniform(.3, 1)
    image = cv2.GaussianBlur(image, (0, 0), .9)
    matrix = cv2.getRotationMatrix2D((225, 200), 25, .8)
    phone = cv2.warpAffine(image, matrix, (450, 400))
    tifffile.imwrite(tmp_path/'canon.tiff', image, photometric='rgb')
    tifffile.imwrite(tmp_path/'phone.tiff', phone, photometric='rgb')
    files = {f['name']:f for f in scan_folder(tmp_path)['files']}
    result = build_pair(tmp_path, files['phone.tiff'], files['canon.tiff'], 'synthetic-sky', 512)
    out = Path(result['output_folder'])
    actual_phone, actual_canon = tifffile.imread(out/'input.tiff'), tifffile.imread(out/'target.tiff')
    assert actual_phone.shape == actual_canon.shape and min(actual_phone.shape[:2]) >= 32
    assert result['matched_stars'] >= 8 and result['fit_rms_px'] < 1.5
    # Compare image signals, not only dimensions or the implementation's reported fit.
    assert np.corrcoef(actual_phone.ravel(), actual_canon.ravel())[0, 1] > .95


def test_changed_during_copy_is_rejected_and_staging_removed(tmp_path, monkeypatch):
    import starfield.pairs as pairs
    files = selection(tmp_path)
    original = pairs.fingerprint
    calls = 0
    def changing(path):
        nonlocal calls
        if path.name == 'phone.jpg':
            calls += 1
            if calls >= 3:
                return '999:999'
        return original(path)
    monkeypatch.setattr(pairs, 'fingerprint', changing)
    with pytest.raises(ValueError, match='during copying'):
        build_pair(tmp_path, files['phone.jpg'], files['camera.jpg'], 'night1')
    assert list((tmp_path/'training_pairs').iterdir()) == []


def test_identical_content_is_not_accepted_as_two_devices(tmp_path):
    photo(tmp_path/'a.jpg', '', '')
    (tmp_path/'b.jpg').write_bytes((tmp_path/'a.jpg').read_bytes())
    files = scan_folder(tmp_path)['files']
    with pytest.raises(ValueError, match='identical bytes'):
        build_pair(tmp_path, files[0], files[1], 'night1')


def test_oversized_header_does_not_abort_scanning_good_photos(tmp_path):
    import struct
    import zlib
    # Valid PNG header, deliberately no huge decoded allocation.
    data = b'IHDR'+struct.pack('>IIBBBBB', 20000, 20000, 8, 2, 0, 0, 0)
    (tmp_path/'oversized.png').write_bytes(b'\x89PNG\r\n\x1a\n'+struct.pack('>I',13)+data+struct.pack('>I',zlib.crc32(data))+b'\0\0\0\0IEND\xaeB`\x82')
    photo(tmp_path/'good.jpg', 'Apple', 'iPhone')
    result = scan_folder(tmp_path)
    assert [f['name'] for f in result['files']] == ['good.jpg']
    assert result['skipped'][0]['name'] == 'oversized.png'
    with pytest.raises(ValueError, match='megapixel'):
        decode_image(tmp_path/'oversized.png')

import json
import html
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from starfield.benchmark.run import load_manifest, load_photo, run_benchmark
from starfield.benchmark.figures import report


def test_report_uses_english_and_preserves_user_labels_and_notes(tmp_path):
    label = 'User label: <\u661f\u7a7a>'
    notes = 'Observer note: \u4fdd\u7559\u539f\u6587 & <unprocessed>'
    record = {'id': 'sample', 'label': label, 'notes': notes,
              'original_size': [128, 128], 'working_size': [128, 128],
              'training_tiles': 48, 'heldout_tiles': 16, 'candidate_count': 1,
              'exif': {}, 'source_black_pixel_fraction': 0,
              'color_profile': 'sRGB', 'container_format': 'JPEG', 'container_frames': 1,
              'injection_status': 'skipped: unsuitable input'}
    row = {'image_id': 'sample', 'method': 'none', 'heldout_span_p90_p10': 1,
           'heldout_rmse': .1, 'highpass_mad': .05,
           'candidate_contrast_abs_p95_pct': 0, 'negative_pixel_fraction': 0}
    report(tmp_path, {'images': [record], 'generated_at_utc': '2026-11-13T00:00:00Z'},
           [row], controlled=True, injected=[])
    document = (tmp_path/'index.html').read_text(encoding='utf-8')
    assert '<html lang="en">' in document
    assert html.escape(label) in document
    assert html.escape(notes) in document
    authored_text = document.replace(html.escape(label), '').replace(html.escape(notes), '')
    assert not re.search(r'[\u3400-\u9fff]', authored_text)
    assert 'not an independent test set or a generalization-error estimate' in document
    assert 'skipped does not mean passed' in document
    assert 'does not show that these sources can be detected above the noise' in document


def test_duplicate_ids_fail_before_outputs_can_be_overwritten(tmp_path):
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'images':[{'id':'x','path':'x.jpg'},{'id':'x','path':'y.jpg'}]}))
    with pytest.raises(ValueError,match='Duplicate'):
        load_manifest(manifest)


@pytest.mark.parametrize('ids',[['arrays'],['CON'],['LPT1'],['A','a']])
def test_output_names_are_portable_and_cannot_collide(tmp_path,ids):
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'images':[{'id':i,'path':'x.jpg'} for i in ids]}))
    with pytest.raises(ValueError):
        load_manifest(manifest)


def test_photo_preserves_source_size_and_never_upsamples(tmp_path):
    path=tmp_path/'test.jpg'
    Image.fromarray(np.full((48,64,3),100,np.uint8)).save(path)
    image,metadata=load_photo(path,128)
    assert image.shape == (48,64,3)
    assert metadata['original_size'] == [64,48]
    assert len(metadata['sha256']) == 64
    assert metadata['domain'].startswith('approximate inverse sRGB')


def test_mpo_uses_primary_image_and_records_ignored_auxiliary_frame(tmp_path):
    primary=Image.fromarray(np.full((48,64,3),80,np.uint8))
    auxiliary=Image.fromarray(np.full((24,32,3),210,np.uint8))
    path=tmp_path/'multi.jpg'
    primary.save(path,format='MPO',save_all=True,append_images=[auxiliary])
    image,metadata=load_photo(path,128)
    assert image.shape == (48,64,3)
    assert image.mean() < .15
    assert metadata['container_format']=='MPO'
    assert metadata['container_frames']==2
    assert metadata['decoded_frame']==0


def test_report_runs_without_truth_labels_and_refuses_stale_output(tmp_path):
    pytest.importorskip('matplotlib')
    y,x=np.mgrid[:128,:128]
    image=np.clip(10+x*.2+y*.15+160*np.exp(-((x-55)**2+(y-60)**2)/5),0,255)
    Image.fromarray(np.repeat(image[...,None],3,axis=2).astype(np.uint8)).save(tmp_path/'input.jpg')
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({'max_side':128,'grid':8,'images':[
        {'id':'sample','path':'input.jpg','label':'Sample','group':'one_exposure','notes':'test'}]}))
    output=tmp_path/'report'
    run_benchmark(manifest,output,run_controls=False)
    rows=json.loads((output/'metrics.json').read_text())
    assert len(rows)==4
    assert all('completeness' not in row for row in rows)
    assert (output/'index.html').is_file()
    assert (output/'sample'/'overview.png').stat().st_size>1000
    arrays=np.load(output/'arrays'/'sample.npz')
    assert arrays['corrected_none'].shape == (128,128,3)
    assert np.allclose(arrays['corrected_none'],arrays['input'],atol=1e-7)
    with pytest.raises(ValueError,match='not empty'):
        run_benchmark(manifest,output,run_controls=False)

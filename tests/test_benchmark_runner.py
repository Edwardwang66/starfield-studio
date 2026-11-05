import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from starfield.benchmark.run import load_manifest, load_photo, run_benchmark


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

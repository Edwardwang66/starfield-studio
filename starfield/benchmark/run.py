"""Usage: python -m starfield.benchmark.run --manifest PATH --output NEW_DIRECTORY."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import platform
import re
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps, ExifTags

from .background import METHODS, evaluate, source_mask, tile_samples


def load_manifest(path):
    path=Path(path).resolve()
    spec=json.loads(path.read_text(encoding='utf-8-sig'))
    if not spec.get('images'):
        raise ValueError('Manifest must contain images')
    seen=set()
    reserved={'arrays','con','prn','aux','nul',*[f'com{i}' for i in range(1,10)],*[f'lpt{i}' for i in range(1,10)]}
    for entry in spec['images']:
        ident=entry['id']
        if ident.casefold() in seen:
            raise ValueError('Duplicate image id')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',ident) or ident.casefold() in reserved:
            raise ValueError('Image IDs must be safe directory names')
        seen.add(ident.casefold())
        entry['path']=str((path.parent/entry['path']).resolve())
    if not 128<=spec.get('max_side',1280)<=4096:
        raise ValueError('max_side must be 128..4096')
    if not 4<=spec.get('grid',16)<=32:
        raise ValueError('grid must be 4..32')
    return spec


def load_photo(path,max_side):
    path=Path(path)
    with Image.open(path) as source:
        if source.width*source.height>80_000_000:
            raise ValueError('Input exceeds 80 megapixels')
        if source.format not in ('JPEG','PNG','MPO'):
            raise ValueError('This pilot accepts JPEG/PNG/MPO rendered inputs only; RAW needs a separate route')
        container=source.format
        frame_count=getattr(source,'n_frames',1)
        source.seek(0)
        exif=source.getexif()
        tags={ExifTags.TAGS.get(k,str(k)):str(v) for k,v in exif.items()
              if k in (271,272,274,305,306)}
        try:
            tags.update({ExifTags.TAGS.get(k,str(k)):str(v)
                         for k,v in exif.get_ifd(34665).items()
                         if k in (33434,33437,34855,37386,36867)})
        except (KeyError,ValueError,TypeError):
            pass
        original=list(source.size)
        # Apply an embedded profile to sRGB when possible. Untagged JPEG is an assumption.
        oriented=ImageOps.exif_transpose(source).convert('RGB')
        color='untagged; assumed sRGB'
        profile=source.info.get('icc_profile')
        if profile:
            import io
            from PIL import ImageCms
            oriented=ImageCms.profileToProfile(oriented,
                ImageCms.ImageCmsProfile(io.BytesIO(profile)),ImageCms.createProfile('sRGB'),outputMode='RGB')
            color='embedded ICC converted to sRGB'
        encoded=np.asarray(oriented,dtype=np.float32)/255
    image=np.where(encoded<=.04045,encoded/12.92,((encoded+.055)/1.055)**2.4)
    scale=min(1.,max_side/max(image.shape[:2]))
    if scale<1:
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    metadata={'filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
              'container_format':container,'container_frames':frame_count,'decoded_frame':0,
              'auxiliary_images':'not used; no gain-map/HDR reconstruction',
              'original_size':original,'working_size':[image.shape[1],image.shape[0]],
              'resize_scale':scale,'exif':tags,'color_profile':color,
              'source_black_pixel_fraction':float(np.all(encoded==0,axis=2).mean()),
              'domain':'approximate inverse sRGB of rendered image; not sensor-linear or calibrated flux'}
    return image.astype(np.float32),metadata


def save_csv(path,rows):
    if not rows:
        return
    with Path(path).open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)


def run_benchmark(manifest,output,run_controls=True):
    from .figures import image_figures, report, source_overview, controls_figure
    from .controls import synthetic_controls, injection_controls
    implementation_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(Path(__file__).parent.glob('*.py'))}
    spec=load_manifest(manifest)
    output=Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output directory is not empty; choose a new run directory')
    # Check every source before creating any results.
    for entry in spec['images']:
        if not Path(entry['path']).is_file():
            raise FileNotFoundError(entry['path'])
    output.mkdir(parents=True,exist_ok=True)
    (output/'arrays').mkdir()
    max_side=spec.get('max_side',1280); grid=spec.get('grid',16)
    smoothing=spec.get('rbf_smoothing',.05)
    records=[];rows=[];sources=[];injected=[]
    for entry in spec['images']:
        image,meta=load_photo(entry['path'],max_side)
        mask,positions=source_mask(image)
        samples=tile_samples(image,mask,grid)
        results={}
        arrays={'input':image,'source_mask':mask,'candidate_positions':positions,
                **{'samples_'+k:v for k,v in samples.items()}}
        for method in METHODS:
            background,corrected,metrics=evaluate(image,mask,positions,samples,method,smoothing)
            rows.append({'image_id':entry['id'],'exposure_group':entry.get('group',entry['id']),**metrics})
            results[method]={'background':background,'corrected':corrected,'metrics':metrics}
            arrays['background_'+method]=background
            arrays['corrected_'+method]=corrected
            arrays['zero_background_'+method]=image-background
        target=output/entry['id'];target.mkdir()
        image_figures(target,entry,image,mask,positions,samples,results)
        np.savez_compressed(output/'arrays'/f"{entry['id']}.npz",**arrays)
        records.append({**{k:v for k,v in entry.items() if k!='path'},**meta,
                        'training_tiles':int(samples['train'].sum()),
                        'heldout_tiles':int((~samples['train']).sum()),
                        'candidate_count':len(positions)})
        sources.append((entry.get('label',entry['id']),image,meta))
        if run_controls:
            injection_rows=injection_controls(image,mask,entry['id'],smoothing)
            injected.extend(injection_rows)
            records[-1]['injection_status']='completed' if injection_rows else 'unavailable: fewer than 3 sufficiently clear injection sites under fixed mask'
        else:
            records[-1]['injection_status']='disabled'
        print(f"Completed {entry['id']}: {meta['working_size']}, {len(positions)} candidate diagnostics",flush=True)
    source_overview(output,sources)
    controlled=synthetic_controls(smoothing) if run_controls else []
    if run_controls:
        controls_figure(output,controlled,injected)
    save_csv(output/'metrics.csv',rows)
    save_csv(output/'synthetic_controls.csv',controlled)
    save_csv(output/'injection_controls.csv',injected)
    (output/'metrics.json').write_text(json.dumps(rows,indent=2,allow_nan=False),encoding='utf-8')
    metadata={'generated_at_utc':datetime.now(timezone.utc).isoformat(),
              'manifest_sha256':hashlib.sha256(Path(manifest).read_bytes()).hexdigest(),
              'software':{'python':platform.python_version(),**{p:importlib.metadata.version(p)
                          for p in ('numpy','opencv-python-headless','Pillow','matplotlib')}},
              'configuration':{'max_side':max_side,'grid':grid,'rbf_smoothing':smoothing,
                  'mask':'positive highpass >4.5 local sigma; 11x11 dilation; shared per image',
                  'holdout':'(tile_row + 2*tile_column) % 5 == 0; tile values excluded from fit; shared mask uses full image; NOT independent validation',
                  'display':'shared input 99.9th percentile scale; asinh(12*x/scale)/asinh(12); fixed zero',
                  'correction':'image - model + shared training-tile RGB median; signed values retained',
                  'controls':run_controls},
              'implementation_sha256':implementation_hashes,
              'images':records}
    (output/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    report(output,metadata,rows,controlled,injected)
    print(f"Report: {output/'index.html'}",flush=True)
    return metadata,rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--skip-controls',action='store_true')
    args=parser.parse_args()
    run_benchmark(args.manifest,args.output,not args.skip_controls)


if __name__=='__main__':
    main()

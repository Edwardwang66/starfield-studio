"""Scientific figures and an offline report; no per-result auto stretching."""
from __future__ import annotations

import html
import json

import numpy as np

from .background import METHODS, LABELS, luminance, tile_samples

COLORS=['#75818d','#3182a3','#b77a27','#8c65ab']


def _plot():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.titlesize':11,
                         'figure.facecolor':'#f7f6f2','axes.facecolor':'#ffffff',
                         'axes.spines.top':False,'axes.spines.right':False,
                         'savefig.facecolor':'#f7f6f2'})
    return plt


def render(image,scale):
    return np.clip(np.arcsinh(np.maximum(image,0)/max(scale,1e-7)*12)/np.arcsinh(12),0,1)


def srgb(image):
    x=np.maximum(image,0)
    return np.clip(np.where(x<=.0031308,x*12.92,1.055*x**(1/2.4)-.055),0,1)


def save(fig,path,pdf=True):
    fig.savefig(str(path)+'.png',dpi=150,bbox_inches='tight')
    if pdf:
        fig.savefig(str(path)+'.pdf',bbox_inches='tight')
    _plot().close(fig)


def source_overview(output,sources):
    plt=_plot()
    fig,axes=plt.subplots(1,len(sources),figsize=(5*len(sources),5),squeeze=False)
    for ax,(label,image,meta) in zip(axes[0],sources):
        ax.imshow(srgb(image));ax.axis('off')
        ax.set_title(f"{label}\nSource {meta['original_size'][0]} x {meta['original_size'][1]}")
    fig.suptitle('Supplied photographs | original rendering, resized for layout',fontsize=17)
    fig.text(.5,.01,'Different crops / processing / source resolutions. Exposure groups are recorded in metadata. NOT a parity comparison.',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.05,1,.91))
    save(fig,output/'sources')


def image_figures(target,entry,image,mask,positions,samples,results):
    plt=_plot()
    title=entry.get('label',entry['id'])
    scale=max(float(np.percentile(image,99.9)),1e-7)
    allbg=np.stack([luminance(results[m]['background']) for m in METHODS])
    lo,hi=float(allbg.min()),float(allbg.max())
    ped=np.median(samples['values'][samples['train']],axis=0)
    deltas=[luminance(results[m]['background']-ped) for m in METHODS]
    limit=max(float(np.max(np.abs(deltas))),1e-7)
    fig,axes=plt.subplots(3,4,figsize=(15,12))
    for j,method in enumerate(METHODS):
        result=results[method]
        axes[0,j].imshow(render(result['corrected'],scale))
        axes[0,j].set_title(LABELS[method])
        bgplot=axes[1,j].imshow(luminance(result['background']),cmap='viridis',vmin=lo,vmax=hi)
        diffplot=axes[2,j].imshow(deltas[j],cmap='coolwarm',vmin=-limit,vmax=limit)
        for row in range(3):
            axes[row,j].set_xticks([]);axes[row,j].set_yticks([])
    for i,label in enumerate(('Corrected image\nshared display curve','Estimated background\nshared color range','Removed spatial field\nshared signed range')):
        axes[i,0].set_ylabel(label,fontsize=11)
    fig.subplots_adjust(left=.09,right=.92,top=.91,bottom=.07,wspace=.08,hspace=.12)
    fig.colorbar(bgplot,cax=fig.add_axes([.94,.37,.012,.22]),label='Approx. linear intensity')
    fig.colorbar(diffplot,cax=fig.add_axes([.94,.08,.012,.22]),label='Approx. linear intensity')
    fig.suptitle(title+' | background correction',fontsize=18)
    fig.text(.5,.02,'Shared mask, samples and holdout. Global RGB pedestal preserved. Display clips negative values; arrays retain them.',ha='center',fontsize=10)
    save(fig,target/'overview')
    # Fractional crops are fixed per source, never selected separately per method.
    rois=entry.get('rois') or [{'label':'Central field','cx':.5,'cy':.5,'width':.28,'height':.28},
                             {'label':'Upper field','cx':.3,'cy':.25,'width':.28,'height':.28},
                             {'label':'Lower field','cx':.65,'cy':.75,'width':.28,'height':.28}]
    h,w=image.shape[:2]
    fig,axes=plt.subplots(len(rois),4,figsize=(14,3.1*len(rois)),squeeze=False)
    for i,roi in enumerate(rois):
        x0=max(0,int((roi['cx']-roi['width']/2)*w));x1=min(w,int((roi['cx']+roi['width']/2)*w))
        y0=max(0,int((roi['cy']-roi['height']/2)*h));y1=min(h,int((roi['cy']+roi['height']/2)*h))
        for j,method in enumerate(METHODS):
            axes[i,j].imshow(render(results[method]['corrected'][y0:y1,x0:x1],scale),interpolation='nearest')
            axes[i,j].set_xticks([]);axes[i,j].set_yticks([])
            if i==0: axes[i,j].set_title(LABELS[method])
        axes[i,0].set_ylabel(roi['label'])
    fig.suptitle(title+' | fixed crops, shared brightness mapping',fontsize=16)
    fig.tight_layout(rect=(0,.04,1,.94))
    fig.text(.5,.01,'These are within-image crops, not registered cross-device fields. No independent contrast normalization.',ha='center',fontsize=10)
    save(fig,target/'crops')
    # Mask and sampling diagnostics.
    fig,axes=plt.subplots(1,2,figsize=(12,6))
    axes[0].imshow(render(image,scale))
    overlay=np.zeros((*mask.shape,4));overlay[mask]=[1,.25,.2,.6]
    axes[0].imshow(overlay)
    if len(positions):
        axes[0].scatter(positions[:,0],positions[:,1],s=35,facecolors='none',edgecolors='#ffc84a',linewidths=.8)
    axes[0].set_title(f'Candidate mask ({mask.mean():.1%}); {len(positions)} diagnostic apertures')
    axes[1].imshow(render(image,scale))
    for split,color,marker,label in [(True,'#65dcaf','o','Fit tiles'),(False,'#ffb657','x','Held-out tiles')]:
        xy=samples['coords'][samples['train']==split]*[w-1,h-1]
        axes[1].scatter(xy[:,0],xy[:,1],s=15,c=color,marker=marker,label=label)
    axes[1].legend(fontsize=9);axes[1].set_title('Same spatial split for every method')
    for ax in axes: ax.set_xticks([]);ax.set_yticks([])
    fig.suptitle(title+' | audit the measurement',fontsize=16)
    fig.tight_layout(rect=(0,.04,1,.94))
    fig.text(.5,.01,'Red regions can include stars, hot pixels and JPEG artifacts. Candidate apertures are not verified stars.',ha='center',fontsize=10)
    save(fig,target/'diagnostics')
    # Spatial profiles use all valid tiles; holdout scoring is separate.
    fig,axes=plt.subplots(1,3,figsize=(15,4))
    for method,color in zip(METHODS,COLORS):
        corrected=results[method]['corrected']
        values=luminance(tile_samples(corrected,mask,grid=int(samples['grid']))['values'])
        for dimension in (0,1):
            bins=samples['indices'][:,dimension]
            unique=np.unique(bins)
            medians=[np.median(values[bins==b]) for b in unique]
            axes[dimension].plot(unique,medians,label=LABELS[method],color=color)
        if len(positions):
            x,y=positions[0]
            patch=luminance(corrected[y-10:y+11,x-10:x+11])
            baseline=np.median(np.concatenate([patch[0],patch[-1],patch[:,0],patch[:,-1]]))
            axes[2].plot(np.arange(-10,11),patch[10]-baseline,color=color,label=LABELS[method])
    axes[0].set(title='Row-wise masked tile medians',xlabel='Tile row',ylabel='Approx. linear intensity')
    axes[1].set(title='Column-wise masked tile medians',xlabel='Tile column')
    axes[2].set(title='Brightest selected candidate: local profile',xlabel='Working pixels from center',ylabel='Local contrast')
    if not len(positions): axes[2].text(.5,.5,'No eligible candidate',transform=axes[2].transAxes,ha='center')
    axes[0].legend(fontsize=8)
    for ax in axes: ax.grid(alpha=.2)
    fig.suptitle(title+' | background and point-source diagnostics',fontsize=15)
    fig.tight_layout(rect=(0,0,1,.91))
    save(fig,target/'profiles')


def controls_figure(output,controlled,injected):
    plt=_plot()
    fig,axes=plt.subplots(1,2,figsize=(13,4.8))
    shapes=['plane','quadratic','broad_hump'];x=np.arange(3)
    for i,(method,color) in enumerate(zip(METHODS,COLORS)):
        means=[np.mean([r['background_rmse'] for r in controlled if r['shape']==s and r['method']==method]) for s in shapes]
        axes[0].bar(x+(i-1.5)*.19,means,width=.18,color=color,label=LABELS[method])
    axes[0].set_xticks(x,shapes);axes[0].set(yscale='log',ylabel='RMSE against known background',title='Synthetic controls: mean of 3 fixed seeds')
    axes[0].legend(fontsize=8);axes[0].grid(axis='y',alpha=.2)
    for method,color in zip(METHODS,COLORS):
        subset=[r for r in injected if r['method']==method]
        if subset:
            axes[1].scatter([r['amplitude_over_mad'] for r in subset],[r['p05_increment_recovered_pct'] for r in subset],label=LABELS[method],c=color,alpha=.7,s=35)
    axes[1].axhline(100,color='#aaa',ls='--',lw=1)
    axes[1].set(xlabel='Injected peak / background high-pass MAD',ylabel='5th percentile incremental contrast recovered (%)',title='Paired injection: eligible inputs only')
    axes[1].legend(fontsize=8);axes[1].grid(alpha=.2)
    fig.suptitle('Known-answer diagnostics | not native-phone completeness or camera parity',fontsize=15)
    fig.tight_layout(rect=(0,.05,1,.92))
    available=', '.join(sorted({r['image_id'] for r in injected})) or 'none'
    fig.text(.5,.01,f'Injected inputs: {available}. PSF sigma = 1.25 px; injection images <=512 px; shared masks and paired subtraction.',ha='center',fontsize=9)
    save(fig,output/'controls')


def report(output,metadata,rows,controlled,injected):
    e=lambda s:html.escape(str(s))
    def number(value):
        return '—' if value is None else f'{value:.4g}'
    sections=[]
    for record in metadata['images']:
        ident=record['id'];label=record.get('label',ident)
        subset=[r for r in rows if r['image_id']==ident]
        baseline=next(r for r in subset if r['method']=='none')['heldout_span_p90_p10']
        body=''
        for row in subset:
            ratio=row['heldout_span_p90_p10']/baseline if baseline>1e-12 else None
            body+=f"<tr><td>{e(LABELS[row['method']])}</td><td>{number(row['heldout_rmse'])}</td><td>{number(ratio)}</td><td>{number(row['highpass_mad'])}</td><td>{number(row['candidate_contrast_abs_p95_pct'])}</td><td>{row['negative_pixel_fraction']:.2%}</td></tr>"
        sections.append(f'''<section id="{ident}" class="dataset"><div class="eyebrow">INPUT / {e(ident)}</div><h2>{e(label)}</h2>
<p>{e(record.get('notes',''))}</p><div class="chips"><span>Source {record['original_size'][0]} × {record['original_size'][1]}</span><span>Working {record['working_size'][0]} × {record['working_size'][1]}</span><span>Fit / held-out tiles {record['training_tiles']} / {record['heldout_tiles']}</span><span>Candidates {record['candidate_count']}</span></div>
<p class="muted">EXIF: {e(json.dumps(record['exif'],ensure_ascii=False))}<br>All-black RGB pixels: {record['source_black_pixel_fraction']:.2%}; color: {e(record['color_profile'])}<br>Container: {e(record['container_format'])}, {record['container_frames']} images; only frame 0 is decoded. Auxiliary images and gain maps are not used for HDR reconstruction.</p>
<figure><a href="{ident}/overview.png"><img loading="lazy" src="{ident}/overview.png" alt="{e(label)}: four methods, background models, and removed components"></a><figcaption>Row 1 shares an input-derived display curve. Row 2 shares a background color scale. Row 3 shows the spatial component actually removed. <a href="{ident}/overview.pdf">PDF</a></figcaption></figure>
<div class="table-wrap"><table><thead><tr><th>Method</th><th>Held-out tile RMSE ↓</th><th>Residual span / input ↓</th><th>High-pass MAD</th><th>Candidate |change| P95 %</th><th>Pixels with negative values</th></tr></thead><tbody>{body}</tbody></table></div>
<p class="muted">The first two metrics measure residuals in background tiles excluded from fitting, not error against ground truth. Candidate changes are relative to local aperture contrast in the input, not faint-star recall or physical photometric accuracy. High-pass MAD is a texture/noise proxy; background correction must not be described as denoising.</p>
<details open><summary>Local comparison: fixed positions and display range</summary><img loading="lazy" src="{ident}/crops.png" alt="Local comparisons in fixed regions"></details>
<details><summary>Inspect the mask and held-out regions</summary><img loading="lazy" src="{ident}/diagnostics.png" alt="Candidate-source mask and fit/evaluation regions"></details>
<details><summary>Background and candidate-source profiles</summary><img loading="lazy" src="{ident}/profiles.png" alt="Background and point-source profile comparisons"></details></section>''')
    links=''.join(f'<a href="#{e(r["id"])}">{e(r.get("label",r["id"]))}</a>' for r in metadata['images'])
    controls=''
    if controlled:
        controls='''<section id="controls"><div class="eyebrow">CONTROLLED TESTS</div><h2>Additional checks with known answers</h2><img src="controls.png" alt="Synthetic background and point-source injection experiments"><p>Left: three synthetic background shapes, each with three fixed noise seeds. Right: known Gaussian point sources are injected into eligible photographs. Paired processing with and without injections measures whether the added contrast is preserved. Injection coordinates are neither given to the fitter nor added to the mask.</p><p>These are unit controls under fixed conditions, not a comprehensive generalization study. Paired subtraction cancels the original noise, so near-100% retention of added contrast does not show that these sources can be detected above the noise. Individual positions and images derived from the same camera exposure are not independent observations.</p><a href="synthetic_controls.csv">Synthetic controls CSV</a> · <a href="injection_controls.csv">Injection controls CSV</a> · <a href="controls.pdf">PDF figure</a></section>'''
    if controlled:
        status='<ul>'+''.join(f"<li>{e(r['id'])}: {e(r.get('injection_status','unrecorded'))}</li>" for r in metadata['images'])+'</ul>'
        controls=controls.replace('</section>','<p>Injection-check availability (skipped does not mean passed):</p>'+status+'</section>')
    document='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Starfield · Background correction study</title>
<style>*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f5f4ef;color:#172831;font:16px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}header{background:#142936;color:#f4f0e7;padding:64px max(24px,calc((100vw - 1120px)/2)) 46px}h1{font-size:clamp(30px,4vw,48px);line-height:1.25;margin:16px 0}h2{font-size:28px;margin:8px 0 14px}.eyebrow{font-size:12px;letter-spacing:2px;color:#a98046;font-weight:700}.intro{max-width:850px;color:#c5d4dc}main{max-width:1180px;margin:auto;padding:32px 24px 70px}nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:30px}a{color:#226c87}nav a{padding:8px 16px;border:1px solid #b9c7ca;border-radius:30px;text-decoration:none}section{padding:30px;background:#fff;border:1px solid #dfE3df;border-radius:12px;margin-bottom:28px}img{display:block;width:100%;height:auto}figure{margin:24px 0}figcaption,.muted{font-size:13px;color:#5f7079}.notice{border-left:4px solid #bc8b43;background:#f9f0de;padding:16px 20px;margin:20px 0}.chips{display:flex;flex-wrap:wrap;gap:8px}.chips span{font-size:12px;padding:5px 10px;background:#edf2f2;border-radius:4px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:12px 10px;border-bottom:1px solid #dee5e4}th{background:#edf2f2}.table-wrap{overflow:auto}details{border-top:1px solid #e1e6e4;padding-top:16px;margin-top:18px}summary{cursor:pointer;font-weight:600;padding-bottom:12px}code{background:#edf2f2;padding:2px 5px;overflow-wrap:anywhere}li{margin:8px 0}footer{font-size:13px;color:#67767b}@media(max-width:650px){section{padding:18px}main{padding:20px 12px}header{padding:36px 22px}}</style>
<header><div class="eyebrow">STARFIELD / EXPERIMENT 01</div><h1>A smoother background. Are the stars still there?</h1><p class="intro">A background-correction benchmark built from existing field photographs. Compare classical methods and record what they remove and change, creating a reproducible starting point for original images and future algorithms.</p></header><main>'''
    document+=f'<nav><a href="#scope">Study scope</a>{links}<a href="#controls">Controlled checks</a><a href="#reproduce">Reproduce</a></nav>'
    document+='''<section id="scope"><div class="eyebrow">PILOT / NOT A CAMERA-PARITY RESULT</div><h2>What this pilot can establish</h2><div class="notice">See each image record for input resolution, provenance, and limitations. Chat-resized images cannot represent the full quality of the original photographs. Different exports of one exposure are not independent scenes. This report does not rank the phone against the camera or claim recovery of faint stars removed by native processing.</div><img src="sources.png" alt="Original rendering of the supplied photographs"><p>Inputs are converted to an approximate inverse-sRGB analysis domain. This does not undo Night mode fusion, Photoshop edits, tone mapping, or compression. Original files remain unchanged. The main experiment subtracts only spatial variation in the background model, preserving a shared RGB pedestal so that darkening the background is not mistaken for improvement.</p><ul><li><strong>Four methods: </strong>No correction, a plane, a quadratic surface, and a smooth thin-plate RBF. These are classical baselines; no algorithmic novelty is claimed.</li><li><strong>Fair comparison: </strong>All four methods share the candidate mask, grid samples, held-out regions, and display parameters for each image. Sample values from a fixed set of approximately 20% of spatial tiles are excluded from fitting. The candidate mask and noise estimate use the full image, and neighboring pixels remain correlated. This is a held-out tile fitting diagnostic, not an independent test set or a generalization-error estimate.</li><li><strong>Metric limitations: </strong>Lower background residuals can still reflect removal of real diffuse structure. Interpret them alongside difference images, point-source profiles, and controlled checks. This version primarily targets stellar point-source fields.</li><li><strong>Scale: </strong>The manifest sets the maximum long edge; small images are not upsampled. This pilot does not register sky fields across devices. Crops are compared only within the same input.</li></ul></section>'''
    document+=''.join(sections)+controls
    document+='''<section id="reproduce"><div class="eyebrow">REPRODUCIBILITY</div><h2>Replace the inputs and rerun</h2><p>Install <code>pip install -e ".[benchmark]"</code> in the repository, update the paths and input descriptions in the manifest, then choose a new output directory:</p><p><code>python -m starfield.benchmark.run --manifest path/to/manifest.json --output path/to/new-report</code></p><p>Runs refuse an existing nonempty output directory to keep old and new results separate. Source SHA256 hashes, working resolution, EXIF, software versions, and experimental parameters are recorded.</p><p><a href="metrics.csv">Photograph metrics CSV</a> · <a href="metrics.json">Metrics JSON</a> · <a href="metadata.json">Data and parameter manifest</a></p><p class="muted">Full local results also include arrays/*.npz: inputs, masks, candidate positions, backgrounds, pedestal-preserving corrections, and signed zero-background arrays. The repository preview excludes these large arrays and the original photographs. All intensity metrics are image-domain diagnostics without absolute photometric calibration.</p></section>'''
    document+=f'<footer>Generated {e(metadata["generated_at_utc"])} · No training / no reinforcement learning / no generative star completion.</footer></main></html>'
    (output/'index.html').write_text(document,encoding='utf-8')

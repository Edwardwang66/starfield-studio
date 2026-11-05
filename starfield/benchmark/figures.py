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
<p>{e(record.get('notes',''))}</p><div class="chips"><span>原始 {record['original_size'][0]} × {record['original_size'][1]}</span><span>工作 {record['working_size'][0]} × {record['working_size'][1]}</span><span>拟合 / 留出块 {record['training_tiles']} / {record['heldout_tiles']}</span><span>候选点 {record['candidate_count']}</span></div>
<p class="muted">EXIF：{e(json.dumps(record['exif'],ensure_ascii=False))}<br>全黑 RGB 像素：{record['source_black_pixel_fraction']:.2%}；颜色：{e(record['color_profile'])}<br>容器：{e(record['container_format'])}，共 {record['container_frames']} 幅图；仅读取第 0 幅，不进行附加图像／增益图 HDR 重建。</p>
<figure><a href="{ident}/overview.png"><img loading="lazy" src="{ident}/overview.png" alt="{e(label)}：四种方法、背景模型及移除分量"></a><figcaption>第一行共用输入决定的显示曲线；第二行共用背景色标；第三行显示实际移除的空间分量。<a href="{ident}/overview.pdf">PDF</a></figcaption></figure>
<div class="table-wrap"><table><thead><tr><th>方法</th><th>留出块 RMSE ↓</th><th>残余跨度 / 原图 ↓</th><th>高频 MAD</th><th>候选点 |变化| P95 %</th><th>含负值像素</th></tr></thead><tbody>{body}</tbody></table></div>
<p class="muted">前两项衡量未参与拟合的背景块残差，不是真值误差。候选点变化以原图的局部孔径对比为参照，不是暗星召回率或物理测光精度。高频 MAD 是纹理／噪声代理，背景校正不应被误称为去噪。</p>
<details open><summary>局部对比：同一位置、同一显示范围</summary><img loading="lazy" src="{ident}/crops.png" alt="固定区域的局部对照"></details>
<details><summary>审计掩膜与留出区域</summary><img loading="lazy" src="{ident}/diagnostics.png" alt="候选星点掩膜和拟合评估分区"></details>
<details><summary>背景剖面与候选星点剖面</summary><img loading="lazy" src="{ident}/profiles.png" alt="背景与星点剖面对比"></details></section>''')
    links=''.join(f'<a href="#{e(r["id"])}">{e(r.get("label",r["id"]))}</a>' for r in metadata['images'])
    controls=''
    if controlled:
        controls='''<section id="controls"><div class="eyebrow">CONTROLLED TESTS</div><h2>已知答案的补充检查</h2><img src="controls.png" alt="模拟背景与星点注入实验"><p>左：三类人工背景，各三个固定噪声种子。右：在每张真实图片上注入已知 Gaussian 点源，通过有／无注入的配对处理测量增量是否保留。注入坐标不提供给拟合器，也不新增到掩膜中。</p><p>这些是固定条件下的单元控制，不是充分泛化实验。配对差分会消去原有噪声，因此接近 100% 的增量保留不代表这些星点能从噪声中检出。点位之间和同源相机图片之间不构成独立观测。</p><a href="synthetic_controls.csv">模拟数据 CSV</a> · <a href="injection_controls.csv">注入数据 CSV</a> · <a href="controls.pdf">PDF 图</a></section>'''
    if controlled:
        status='<ul>'+''.join(f"<li>{e(r['id'])}：{e(r.get('injection_status','unrecorded'))}</li>" for r in metadata['images'])+'</ul>'
        controls=controls.replace('</section>','<p>注入检查的可用性（跳过不代表通过）：</p>'+status+'</section>')
    document='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Starfield · 背景校正实验</title>
<style>*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f5f4ef;color:#172831;font:16px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}header{background:#142936;color:#f4f0e7;padding:64px max(24px,calc((100vw - 1120px)/2)) 46px}h1{font-size:clamp(30px,4vw,48px);line-height:1.25;margin:16px 0}h2{font-size:28px;margin:8px 0 14px}.eyebrow{font-size:12px;letter-spacing:2px;color:#a98046;font-weight:700}.intro{max-width:850px;color:#c5d4dc}main{max-width:1180px;margin:auto;padding:32px 24px 70px}nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:30px}a{color:#226c87}nav a{padding:8px 16px;border:1px solid #b9c7ca;border-radius:30px;text-decoration:none}section{padding:30px;background:#fff;border:1px solid #dfE3df;border-radius:12px;margin-bottom:28px}img{display:block;width:100%;height:auto}figure{margin:24px 0}figcaption,.muted{font-size:13px;color:#5f7079}.notice{border-left:4px solid #bc8b43;background:#f9f0de;padding:16px 20px;margin:20px 0}.chips{display:flex;flex-wrap:wrap;gap:8px}.chips span{font-size:12px;padding:5px 10px;background:#edf2f2;border-radius:4px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:12px 10px;border-bottom:1px solid #dee5e4}th{background:#edf2f2}.table-wrap{overflow:auto}details{border-top:1px solid #e1e6e4;padding-top:16px;margin-top:18px}summary{cursor:pointer;font-weight:600;padding-bottom:12px}code{background:#edf2f2;padding:2px 5px;overflow-wrap:anywhere}li{margin:8px 0}footer{font-size:13px;color:#67767b}@media(max-width:650px){section{padding:18px}main{padding:20px 12px}header{padding:36px 22px}}</style>
<header><div class="eyebrow">STARFIELD / EXPERIMENT 01</div><h1>背景更均匀，星点还在吗？</h1><p class="intro">以现有外拍照片搭建背景校正 benchmark。先比较经典方法，记录它们移除了什么、改变了什么，为后续原图和改进算法建立可重复的起点。</p></header><main>'''
    document+=f'<nav><a href="#scope">实验边界</a>{links}<a href="#controls">受控检查</a><a href="#reproduce">复现</a></nav>'
    document+='''<section id="scope"><div class="eyebrow">PILOT / NOT A CAMERA-PARITY RESULT</div><h2>本轮能说明什么</h2><div class="notice">输入分辨率、来源与限制见各图片记录；如果使用聊天缩小图，它不能代表原始照片的完整质量。同一次曝光的不同导出不能算独立场景。这里不报告手机与相机谁更好，也不声称恢复了原生处理已删除的暗星。</div><img src="sources.png" alt="三张输入照片的原始显示"><p>所有输入先转成近似 inverse-sRGB 分析域；这不会撤销夜景合成、Photoshop 调整、色调映射或压缩。原文件不改动。主实验仅扣除背景模型的空间变化，保留共同 RGB 基准亮度，避免把“压黑背景”当作改善。</p><ul><li><strong>四组：</strong>不校正、平面、二次曲面、平滑薄板 RBF。均为经典基线，当前没有宣称算法创新。</li><li><strong>公平性：</strong>每张图的四组共用候选掩膜、网格样本、留出区域和显示参数。固定约 20% 空间块的样本值不进入模型拟合。候选掩膜与噪声估计使用全图，邻近像素也存在相关性，因此这只是留出块拟合诊断，不是独立测试集或泛化误差。</li><li><strong>指标约束：</strong>背景残差较低可能仍意味着误删真实弥散结构；需要结合差分、星点剖面与受控检查判断。该版本主对象为点源星场。</li><li><strong>尺度：</strong>长边上限由 manifest 指定；不放大小图。这一轮没有跨设备天区配准，局部图只在同一输入内部比较。</li></ul></section>'''
    document+=''.join(sections)+controls
    document+='''<section id="reproduce"><div class="eyebrow">REPRODUCIBILITY</div><h2>替换原图后，原样重跑</h2><p>在仓库安装 <code>pip install -e ".[benchmark]"</code>，修改 manifest 中的路径与输入说明，然后使用一个新的输出目录：</p><p><code>python -m starfield.benchmark.run --manifest path/to/manifest.json --output path/to/new-report</code></p><p>输出目录已存在且非空时会拒绝运行，避免新旧结果混合。原片 SHA256、工作分辨率、EXIF、软件版本和实验参数均已记录。</p><p><a href="metrics.csv">真实图指标 CSV</a> · <a href="metrics.json">指标 JSON</a> · <a href="metadata.json">数据与参数记录</a></p><p class="muted">本地完整结果另有 arrays/*.npz：输入、掩膜、候选位置、背景、保留亮度基准的校正结果及零背景有符号数组。仓库预览版不含这些大数组，也不含原始照片。所有强度指标都是图像域诊断，未经绝对测光校准。</p></section>'''
    document+=f'<footer>Generated {e(metadata["generated_at_utc"])} · No training / no reinforcement learning / no generative star completion.</footer></main></html>'
    (output/'index.html').write_text(document,encoding='utf-8')

# skybg stand-in

A re-implementation of the helpers of `../background/skybg` (coarse sky, star mask, grid statistics, poly2 and P+R),
written before the original package was available to the noise module. The noise run (`noise72`), the symmetric
deconvolution run (`gx72`) and the chain run (Table 6) used it, so their scripts select it
(`SKYBG_REPRO=research/skybg_standin`). Its coarse sky uses star-clipped 72 px blocks instead of 64 px block medians,
which moves the raw row from SNR50 3.88 to 3.82 and the Canon truth from 887 to 859 stars at phone SNR 2-10; P+R
alone gives +0.07 instead of +0.08 mag. It has no GraXpert BGE.

# Running the denoiser on DataHub

The repository does not need to contain the DNG files. Clone the repository,
copy or mount `dataset_iphone14pro/`, and install `ml_requirements.txt` in the
DataHub environment.

The training script uses a self-supervised leave-one-out burst average, so no
`target_path` column is required. Each frame is the input and the mean of the
other frames in the same capture group is the temporary target. This assumes
the burst has been aligned; it is a Noise2Noise-style approximation, not a
clean ground-truth reference.

```bash
python -m pip install -r research/noise_low_light/ml_requirements.txt
python -m research.noise_low_light.train \
  --manifest research/noise_low_light/manifest.csv \
  --epochs 20 \
  --device cuda
```

If CUDA is available, the script uses it automatically. Otherwise it runs on
CPU for pipeline checks. Keep all frames from one capture burst in one split.

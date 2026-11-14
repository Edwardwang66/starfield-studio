# One-folder training pairs

**Goal:** Both devices save/import photos into one Mac folder, with a simple English UI to scan, choose a pair and save aligned/cropped training candidates there.

**Design:** EOS Utility owns Canon USB; native iPhone Camera + Image Capture/AirDrop supplies phone files. Studio does not claim either device in this workflow. A dedicated folder workbench bypasses session/live-stack/connection calibration requirements. Explicitly selected phone and Canon files are copied immutably, hashed, registered afresh, and cropped using the existing alignment pipeline. A successful pair publishes atomically under `training_pairs/pair_<id>/`, including originals, `input.tiff`, `target.tiff`, `valid_mask.png`, geometry, metadata and preview images. Do not infer pairs from transfer order or treat geometric alignment as ground-truth quality validation.

**Stack:** FastAPI, existing alignment/OpenCV/astroalign, Pillow + pillow-heif for native HEIC import. Rendered input decoding uses the primary SDR 8-bit image; preserve original HDR/RAW files. Profile conversion/encoding caveats are recorded. UI only needs capture folder, optional group label, two file selectors and Align & save pair. Pair metadata retains group ID; no random patch-level train/test split.

**Bounds:** Top-level folder scan only; <=200 supported files and <=256 MiB each. Reject symlinks, source filename traversal, same-file pairs, known wrong-device assignments, and source changes between scan/copy. Serialize pair builds; do not expose incomplete outputs. No automatic deletion or overwrite of capture originals. Busy/corrupt inputs leave actionable errors. Files and previews require the existing API token.

- [x] Add failing tests for folder classification, immutable source copies, edited-source rejection, pair publication and auth.
- [x] Implement HEIC decode and test generated HEIC input; add dependency to actual Mac setup requirements.
- [x] Implement standalone pair workbench API, English UI and portable folder output.
- [ ] Validate with synthetic geometry and existing pilot photos; review, regression tests, publish and inspect Mac CI.

**Review focus:** UI response races when changing folders; aliases/symlinks and overwritten camera filenames; partial copies or failed registration; wrong camera/phone labels; rendered HEIC being misrepresented as sensor-linear truth.

Validation: synthetic registration and atomic training-pair export pass. Final local regression: 114 Python tests and 20 JavaScript tests passed after fixing oversized-header handling and custom-group continuity. Independent review accepted those fixes. Existing compressed pilot phone/Canon JPEG pairs fail current registration verification after correct Display P3 profile conversion; they are rejected with no staged/published pair, rather than weakening thresholds. Hardware USB capture/import and native-browser visual checks remain unverified here. Final CI pending.

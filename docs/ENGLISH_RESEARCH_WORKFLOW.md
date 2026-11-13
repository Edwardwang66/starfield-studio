# English app and research workflow

This release follows the most recently uploaded proposal, **Preserving Stars in Smartphone Astrophotography Through Camera Supervision**: noise, sky-background gradients and mild defocus. It does not change the separately open LaTeX document, which describes an earlier registration-focused, on-device project.

The Mac workspace, iPhone capture app, app-authored errors, permission explanations and device connection messages are now English. Saved names/notes remain exactly as entered. Operating-system dialogs and system error details may follow the device language.

## Update both devices

Stop the running Mac service with Control-C. From the existing repository directory:

```bash
git pull --ff-only
bash "Setup Mac.command"
bash "Start Studio.command"
```

Keep local edits if Git reports a conflict; do not reset or delete the data folder. In Xcode, open `ios/StarCapture/StarCapture.xcodeproj` and Run on the iPhone with the existing signing team. Update in place: deleting the app can delete unsent originals.

## Connect and capture

1. Connect Canon by data USB cable. Set **Choose USB connection app → Photo Import/Remote Control**. Quit EOS Utility/Image Capture for direct control; alternatively use EOS Utility with **Folder sync** instead of direct capture.
2. Select **Detect camera**, choose the Canon port if necessary, and capture one test frame. **Check USB & driver / Export diagnostics** collects diagnostic information if control fails.
3. Select **Phone connection details** on the Mac. On iPhone, save the Mac address, access token and session ID, then select **Test saved connection**. A heartbeat verifies connectivity; a received photo verifies transfer separately.
4. USB phone transfer uses Personal Hotspot, not merely a charging connection. The app must remain in the foreground. Saved originals and retry queues survive connection loss.

These changes do not constitute physical-device testing. A successful build is not evidence that a particular cable, USB owner or camera firmware works.

After completing both connection steps, use [Common-view alignment](COMMON_VIEW_ALIGNMENT.md) to capture a fresh reference pair, inspect the shared crop and export the geometry. The reference-pair calibration does not automatically transform later research outputs.

## Research comparisons

Use a fixed lens, exposure, ISO, focus and RAW mode within a capture sequence. Stop capture and wait for processing to finish, then open **Research · Phone-only restoration**. All inference inputs come from phone originals; Canon pixels and test-derived PSFs never enter this path.

| Study | Runnable comparison | Fixed factors / limits |
|---|---|---|
| Noise — Junchi | Inverse-variance weighted mean vs sigma-clipped weighted mean | Same accepted frames, saved transforms, weights, quadratic sky and display stretch. At least three accepted frames. |
| Background — Ke | Constant, plane, quadratic surface and smooth RBF | Same weighted stack, source mask and held-out background sample scheme. |
| Defocus — Edward | No deblurring vs background-aware RL followed by h0 | Same weighted stack and quadratic sky. Current Gaussian PSF is a declared hypothesis, not calibrated phone optics. |

Noise clipping uses a temporal median and MAD pilot per RGB channel with the existing frame noise estimate as a scale floor. A single temporary file stores aligned observations; bounded row tiles avoid retaining the full decoded burst in RAM. If scratch space is insufficient or preparation fails, the noise comparison is explicitly unavailable; other successful diagnostics remain visible. Clipping may still reject legitimate changing sources or PSF mismatch. This is a classical control, not a validated new faint-star preservation method.

The noise panel reports the rejected **channel-sample** fraction within the common eroded region, not a false-star rate. `noise-sample-support.tiff` and `noise-sample-rejections.tiff` are uint16 counts, not photographs. `noise-clipped-stack.tiff` retains sky; `noise-clipped-signed.tiff` subtracts exactly the original mean stack's quadratic sky. `quadratic-no-deblur.png` is its weighted-mean visual control. All comparison PNGs use the same recorded display stretch; TIFF values remain unstretched, including negative sky-subtracted values.

P0 remains a prototype because sensor calibration, phone PSF validation and scientific scoring are incomplete. P1 (noise CNN), P2 (U-Net) and P3 (GraXpert) are listed as unavailable until their required trained/pinned models and input contracts are implemented. Classical outputs are never relabeled as these learned methods. Training targets and independent deep evaluation references remain separate roles.

## Prepare the benchmark

Save **Capture groups & study labels** for each session before selecting **Benchmark preparation → Refresh**:

- Keep related phone sequences, focus series, Canon targets and derived images in the same capture group and dataset split.
- Label phone data as a custom burst or native Night mode. Label Canon data as C1, C2, a training target or an independent deep evaluation reference. Different Canon roles require different sessions.
- Record each device's measured acquisition duration, including gaps. Do not infer it by multiplying nominal exposure by file count or relabel the native Night-mode displayed duration as a custom burst budget.
- Use the same comparison grid ID only after defining the common sky crop, angular sampling and output grid. This ID records an operator decision; it does not perform alignment.
- Assign a reference set ID to independent reference captures. The app flags exact reference-file overlap with C1/C2 and with training targets across the local inventory. Different hashes do not prove independence because processed derivatives can differ byte-for-byte.

The preparation report inventories manifest-listed light files and lists missing inputs, inconsistent splits/grids and unmatched declared phone/C2 budgets. Manually excluded files are omitted. Failed, rejected and pending live-preview files remain listed with separate status counts: a preview registration failure does not prove that the original is unusable for research. All inputs still need independent quality checks. File counts are not exposure counts: RAW+JPEG pairs, precomputed stacks and ProRAW need inspection. Reports are explicitly bound to the requested session. Session changes or edits to study metadata invalidate the displayed report; select Refresh again. Export JSON preserves the report.

Even a complete inventory is **prepared, unvalidated**, never a benchmark pass. Recall, FP/MP, precision, F1, localization and camera parity remain uncomputed until independent labels, reference completeness, frozen validation detector settings, common valid regions and one-to-one matching are implemented. The report always carries `status: not_scored` and `parity: null`.

## Runtime and provenance

The research comparison currently runs on the desktop CPU. The iPhone captures/saves/uploads; full on-device restoration is not implemented. The optional 5090 bridge remains the separate live-preview worker path. Working resolution, accepted/rejected inputs, transforms, hashes, clipping settings, runtime, source masks and the proposal protocol are recorded with each research run. The `<1 GB / <30 s` mobile targets are not measured guarantees.

The existing single phone Night-mode JPEG can test background correction and the application flow. It cannot establish temporal denoising performance or camera parity. Original RAW/burst/reference data are still required for those conclusions.

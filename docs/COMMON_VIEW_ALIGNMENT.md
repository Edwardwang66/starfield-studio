# Common-view alignment after connection

Update the Mac checkout, stop the old service, and rerun setup so the new registration dependency is installed:

```bash
git pull --ff-only
bash "Setup Mac.command"
bash "Start Studio.command"
```

This feature changes the Mac app only; it uses the existing StarCapture upload/heartbeat protocol. Keep StarCapture in the foreground.

## Field procedure

1. Connect the iPhone to the active session and verify its handshake. Connect Canon by USB and select **Detect camera**. Complete both connection steps before taking the reference images.
2. Set the final zoom, pointing and focus on both tripods. Aim at an overlapping star field, using enough bright stars spread across the image. Avoid saturated/defocused stars where possible.
3. In **Common-view alignment · Connection setup**, select **Take one Canon reference**. Use 1 frame in StarCapture and take the phone reference. This does not trigger the phone remotely or synchronize the shutters. If using EOS Utility, take the Canon photo there and let folder sync import it instead.
4. Stop capture/folder sync and wait for queued processing. Choose the reference files, confirm that they represent the current setup rather than delayed uploads, and select **Align & crop reference pair**.
5. Inspect **Canon · Shared crop**, **iPhone · Shared crop**, and the **50/50 overlay**. Stars should occupy the same positions. Download the paired TIFFs, PNGs, overlay and `alignment.json`. If the overlay shows doubled stars or the retained region is unsuitable, adjust pointing/focus and take another pair.

After a Canon reconnect, explicitly use **Detect camera**. After a zoom/focus/pointing change, select **New alignment** and take fresh references. Idle USB unplugging and physical tripod movement are not reliably observable by this app. A re-established/expired phone heartbeat, Canon errors/detection, new/opened session, server restart, port change or live stack reset invalidates the current setup. Routine phone heartbeats do not invalidate it.

Historical results and originals are preserved. Only new, non-excluded light frames received after the current setup began can be selected (latest 100 per device shown). Receive time is not capture time: the operator confirmation is necessary for queued transfers. For offline checks of old images, create a new session and import both files there; do not label the result a live device calibration. Duplicate imports in an existing session do not create fresh references.

## Geometry and limits

- Registration first tries bright-star triangle matching with [astroalign](https://astroalign.quatrope.org/en/latest/api.html), then a RANSAC similarity fit with at least eight distinct matched stars. Repeated centroids on quantized plateaus are deduplicated.
- If that fit fails, [SEP](https://sep.readthedocs.io/en/stable/tutorial.html) local-background source detection supplies a broader catalog. Triangle matching seeds mutual-nearest correspondences; a projective transform is fitted with RANSAC on two thirds of those pairs. At least eight withheld correspondences and half of the withheld candidates must agree within 3 working pixels; their RMS must be at most 2 pixels. The final transform is not refitted on the withheld points. These checks validate candidate geometry, not an independent astronomical catalog. Triangle matching is randomized; the full accepted transform and correspondences are saved.
- The crop is the largest axis-aligned rectangle inside both the bilinear sampling support and the convex hull of matched stars, with an eroded border. A crop narrower than 32 pixels or covering less than 8% of the phone working image is rejected. This intentionally sacrifices field of view to avoid unconstrained edges.
- CPU processing uses a working long edge up to 1536 pixels. Matrices map decoded Canon working pixel centers `(x,y)` into decoded iPhone working pixel centers. The JSON stores decode dimensions, transform, crop `(x,y,width,height)`, hashes and matching residuals. It is not a matrix for raw Bayer pixels; decode orientation and resize must be reproduced first.
- TIFFs preserve the decoded linear values (rendered JPEGs use approximate inverse sRGB), with bilinear resampling on the Canon side. No photometric/flux-area correction, PSF matching or scientific camera-parity scoring is performed. PNGs use **independent display stretches for geometry inspection**, not a fair brightness/SNR comparison.
- This aligns the selected **reference pair**. It neither mixes Canon pixels into phone reconstruction nor automatically warps subsequent live stacks or research outputs. Later comparison images require their own registration to account for acquisition times, sky motion and their respective stack reference frames. Do not reuse the frozen matrix indiscriminately for a long sequence.
- The setup calibration ID is not automatically copied into the benchmark's declared grid ID. A benchmark still requires all arms on a verified common region/sampling, independent references and controlled acquisition budgets.

If insufficient stars, severe distortion, defocus, tiny overlap or unrelated sky prevents a reliable fit, the app reports a failure and does not publish a successful calibration. Better references are needed; stars are not synthesized.

## Validation

Tests cover arbitrary scale/rotation, synthetic perspective geometry, withheld-star checks, duplicate detections, valid cropping, authentication, fresh-reference enforcement, reconnect/session races, immutable original hashes, downloadable real computed assets and restart invalidation. CI runs the Mac installation dependency path before desktop tests. Hardware camera/phone/cable behavior must still be verified on the user's Mac.

An exploratory run on the existing compressed phone Night mode image and edited Canon JPEG found a projective match and produced a conservative shared crop. This is a geometry smoke test, not a full-resolution benchmark or an independent accuracy measurement.

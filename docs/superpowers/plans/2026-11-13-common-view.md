# Common-view calibration implementation plan

**Goal:** After connecting the devices, acquire one reference image per device and explicitly calibrate their shared view in the English Mac UI.

**Design:** Keep originals and both reconstruction pipelines independent. Fit Canon-to-phone similarity geometry using astroalign bright-star correspondences; if necessary use SEP detections and a projective fit with withheld-star checks. Reject weak/degenerate fits, and crop both references to the largest fully supported rectangle inside the matched-star hull on the phone working grid. Export paired TIFF/PNG previews, overlay and JSON provenance. This is geometric setup, not a photometric benchmark or automatic alignment of future exposures. The perspective fallback was added after the real pilot pair failed the initial similarity-only check.

**Tech stack:** Existing Python/FastAPI, OpenCV, astroalign, vanilla JS. CPU work bounded to 1536-pixel long edge.

**Lifecycle:** New server/session, explicit Canon detection, expired/re-established phone heartbeat, Canon errors, stack reset and manual setup changes require fresh references. A connection cycle has an epoch and receive-time cutoff. Requests must bind the current session and epoch, name both input frames, and confirm the pair reflects the current setup. Heartbeats do not otherwise invalidate it. Preserve old results for traceability, but never present them as current. Canon unplugging while idle is not observable without a new probe; UI instructs Detect after reconnecting. Lens/pointing changes require explicit New alignment. No hardware shutter synchronization or remote iPhone shutter is claimed.

**Constraints:** English app; no camera pixels in phone restoration; no metadata-only claim of camera parity. Resampling is not flux calibrated. Estimated fit residuals are not external accuracy. Long bursts need their own time-dependent registration.

- [x] Add geometry tests: arbitrary rotation/scale/translation, full valid crop, disjoint/insufficient/degenerate stars, synthetic file exports.
- [x] Implement `starfield/alignment.py`, add astroalign dependency, validate existing pilot photos without claiming ground truth.
- [x] Add epoch-bound API, lifetime invalidation and race/auth/session tests in `tests/test_alignment_api.py`.
- [x] Add English setup panel, one-frame Canon capture, explicit reference selectors, confirmation and aligned outputs/downloads; test stale UI context and controls.
- [x] Document limitations and procedure; independent review; full Python/JS checks. Local result: 98 Python and 17 JavaScript tests passed. GitHub Actions checks Mac installation dependencies, desktop tests and unsigned iOS build on push; verify that run before delivery.

**Review focus:** stale results after reconnect; delayed uploads mistaken for current setup; field mismatch; multitab session changes during work; unsupported pixels or brightness stretches misinterpreted as a fair scientific benchmark.

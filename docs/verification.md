# Verification record

Verified on the Windows development computer on **2026-11-04 PST** (2026-11-05 UTC). These results concern the implementation and synthetic-data pipeline; they do not establish real-camera performance or camera-quality parity.

## Automated checks

| Check | Result | Scope |
|---|---|---|
| `python -m pytest -q` | **34 passed** | Desktop API, durable capture records, adapters, alignment/fusion, worker authentication, restart recovery, deduplication, export, remote client and nonblocking network discovery |
| `node --test tests/test_ui.cjs` | **9 passed** | UI request authentication, binary uploads/downloads, origin restrictions, error handling, frame counts and small-noise formatting |
| `python ios/StarCapture/tools/check-project.py` | **Passed** | 10 app Swift source files, 37 project objects, Info/privacy plists and shared Xcode scheme references |

The Python run produced one upstream Starlette/httpx deprecation warning. The Swift check is structural validation only: it does not compile Swift or run the iOS tests.

The [final GitHub workflow](https://github.com/Edwardwang66/starfield-studio/actions/runs/41973661590), on implementation commit `ab0d982`, **passed all three jobs**: desktop tests on macOS and Linux, plus `swift test`, plist checks and unsigned `xcodebuild` through `tools/check-mac.sh` on macOS. This verifies desktop test execution and compilation on hosted Macs; Apple signing, installation and hardware capture still require the user's devices. The workflow reports upstream Node action-runtime deprecation warnings, not build failures.

A macOS desktop diagnostic run exposed synchronous hostname resolution blocking `/api/state` in `socket.getaddrinfo`. Network discovery now runs independently in a daemon thread, and a regression test verifies that a slow resolver cannot block status responses or service shutdown.

The processing tests include translated and rotated synthetic stars, decreasing noise, valid overlap normalization, rejection without changing a valid stack, and recovery of a faint star that is not detected in an individual frame. The latter reaches greater than 5σ aperture SNR after 24 aligned frames in the specified synthetic test. This is a regression test, not a measured limiting-magnitude result for the phone.

## Real HTTP bridge test

Two disposable Python services were started on this computer: a worker at `127.0.0.1:8766`, and a desktop hub at `127.0.0.1:8767` configured to use that worker. This exercised actual TCP/HTTP requests; the worker was not replaced by a test double.

1. Unauthenticated worker access returned HTTP 401.
2. The hub's demo generated 12 synthetic images and retained all 12 originals.
3. The worker received two independent streams: **6 iPhone frames and 6 Canon frames**. All frames were accepted; neither stream used the other device's pixels.
4. The hub served both returned PNG previews through its authenticated download route. The previews were different, as expected for independent input noise.
5. Both on-demand linear TIFF exports succeeded through the hub.
6. Both temporary services were stopped after the check.

| Output | iPhone stream | Canon stream |
|---|---:|---:|
| Accepted frames | 6 | 6 |
| Actual worker backend | CPU | CPU |
| PNG preview bytes | 492,967 | 441,100 |
| TIFF bytes | 2,359,728 | 2,359,728 |
| TIFF dimensions | 384 × 512 × 3 | 384 × 512 × 3 |
| TIFF dtype | float32 | float32 |

The disposable run took 2.44 seconds including startup, processing, exports and shutdown. Its small synthetic images and local network make this unsuitable as a full-resolution capture or network-throughput benchmark. Local raw evidence is in `.runtime/bridge-f565fb/report.json`; this disposable directory and all tokens are excluded from the repository.

## Still requiring the actual equipment

- User-Mac signing and installation on the iPhone; the hosted Mac unsigned build and Swift tests passed as noted above.
- iPhone RAW capability/format, AVFoundation capture and background/interruption behavior.
- R5 Mark II USB control through the installed gphoto2 version, or EOS Utility folder delivery; actual CR3 decode.
- MacBook resource use and full-resolution capture cadence with both devices connected.
- Wi-Fi, hotspot, SSH/private VPN and home-to-field network behavior. The HTTP bridge test used one Windows computer.
- CUDA execution and GPU performance. No PyTorch/CUDA installation or GPU execution was performed for this check. The implemented CUDA option accelerates accumulation only.
- Real sky measurements, false-star rates, photometry and controlled phone-versus-camera benchmarks. No camera parity claim is made.

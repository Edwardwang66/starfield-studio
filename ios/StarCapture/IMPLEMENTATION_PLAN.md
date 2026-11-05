# StarCapture Implementation Plan

**Goal:** A native iPhone RAW sequence recorder that can be opened in Xcode and deployed to the user's phone tonight.

**Architecture:** SwiftUI interface, serial AVFoundation capture engine, independently testable burst lifecycle, append-only frame records and local export. No third-party runtime dependencies.

**Tech stack:** Swift 5 language mode; iOS 17+; SwiftUI, AVFoundation, CoreMotion, Foundation. Use an Xcode version that supports the device's installed iOS.

**Spec:** DESIGN.md. Execute locally in this session; deployment and device checks run on the user's Mac/iPhone.

1. Write state-machine tests for cancellation, single-in-flight capture, exact frame count, errors and duplicate callbacks. Implement the pure Swift lifecycle and include a SwiftPM test target.
2. Implement camera configuration, hardware ranges, locked controls, serialized captures, timeouts and interruption handling. Keep unsupported capabilities explicit.
3. Implement atomic DNG and manifest saves, append-only metadata, optional relative attitude and coordinated ZIP export. Add a portable folder audit and exercise good/corrupt/interrupted synthetic sessions.
4. Implement the dark UI, preview enlargement, bounded inputs, capture progress, stop button and archive export.
5. Supply the Xcode project, privacy strings, shared scheme and Mac build command. Check project references and packaging; document unrun Xcode/device validation explicitly.
6. Supply installation instructions and an indoor acceptance checklist before nighttime use. Package the project and report verified versus pending checks.

Review focus: permission denial; unsupported RAW/control ranges; stop/background while saving; disk-write failure; stale callbacks from a previous capture. Device tests also cover optical focus, actual EXIF settings, long captures and export through Files.

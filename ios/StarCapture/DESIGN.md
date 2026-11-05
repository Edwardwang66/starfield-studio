# StarCapture — tonight's acquisition build

The user needs an iPhone 18 Pro Max camera tool for tripod astrophotography tonight and has access to a Mac with Xcode. Deliver a native, dependency-free Xcode project, not a web camera or a simulated capture UI.

Scope: rear physical wide camera; live preview with preview-only enlargement; hardware-reported manual exposure/ISO/focus; locked white balance; explicitly selected Bayer RAW or available Apple ProRAW; 1/16/32/64-frame sequences; start delay and post-save gap; light/dark labels; per-frame metadata; optional 10 Hz relative attitude; local folders and ZIP export. No stacking, night-mode replication, catalogue injection, automatic purchases, network calls or App Store release.

Camera and file operations run on one serial queue. Only one capture can be in flight. Both DNG and metadata must be written before advancing. Cancellation during capture waits for that result; errors preserve previous files. Interruptions end the run, which is never silently resumed. A hardware capability failure remains visible. Focus positions are not distances and 1.0 is not guaranteed perfect infinity. Use image inspection.

Each session contains `session.json`, `frames.jsonl`, independent `frame_0001.dng` files, and optional `motion.csv`. RAW encoding, timestamps and reported exposure are recorded explicitly. ProRAW is a separate processed-RAW mode. The manifest distinguishes running/completed/stopped/failed sessions and supports inspection of incomplete runs after a crash. Exports snapshot existing data without deleting originals.

Verification: meaningful pure Swift state-machine tests; portable capture-folder audit and tests; Xcode project consistency and source parsing where available; Mac build command and device acceptance checklist. The current Windows host cannot establish an iOS build or actual device behavior. No claim of successful device execution before those checks.

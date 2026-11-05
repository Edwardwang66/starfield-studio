# iOS verification status — 2026-11-04

This is the Starfield Studio integrated copy of StarCapture. The original capture app remains separate; this copy adds the Mac upload queue and connection UI.

## Executed on the Windows development host

- `python tools/check-project.py`: structural consistency passed for 10 app Swift source files, 37 project objects, Info.plist, PrivacyInfo.xcprivacy and the shared scheme.
- The capture-audit Python tests can run on this host. Their latest result is reported by the project-level verification, not inferred from the historical original app.
- Manual review covered persistence before upload, immutable per-frame destinations, SHA-256 streaming, per-host Keychain credentials, redirect rejection, exponential retry, light/dark metadata, archive recovery and the explicit pending-queue repair flow.

Queue repair requires syncing paused and no active request. It returns a replacement queue snapshot, atomically persists it and only then resumes with the requested destination. On persistence failure, the in-memory queue rolls back. Original DNGs and confirmed-transfer records are never removed by this operation. The UI requires confirmation because changing a queued frame's destination changes its experiment session.

These checks do not establish that the app compiles or works on an iPhone.

## Not executed here

- SwiftPM core tests, including capture lifecycle, queue JSON round trips, destination validation, metadata preservation and queue retargeting.
- Xcode compilation, signing and installation.
- Camera/RAW capability, optical focus, actual exposure metadata, sustained capture and export on the user's phone.
- Real-device foreground upload, offline retry, restart recovery or queue-repair UI.

This Windows host has no Swift compiler or Xcode. No Swift build or physical-device result is claimed.

## Required on Mac and iPhone

Run `bash tools/check-mac.sh` for Swift tests and unsigned iOS compilation. Then follow `README_今晚安装.md` for signing and `README_Mac同步.md` for Mac pairing. Validate a single RAW, a short burst, stop/interruption, offline/reconnect, app restart, incorrect token, incorrect session ID and explicit queue repair. Verify the Mac receives the expected hashes and light/dark types; open the RAW originals in a real decoder.

The phone component remains a RAW acquisition and transfer prototype; the desktop preview implementation does not constitute a measured claim of camera-equivalent image quality.

# Starfield Studio implementation plan — 2026-11-04

Goal: ship a private, self-contained repository with an Apple Silicon Mac control UI, independent iPhone and Canon ingestion/stacking, and an optional authenticated remote compute bridge.

## Design and acceptance

- FastAPI local service serves a static browser UI; no frontend build step. Default bind is loopback. LAN use is explicit and authenticated with a per-install random token.
- iPhone native app records RAW locally before uploading, retains a persistent retry queue, and uses stable frame identifiers and checksums. Device capture capability is queried at runtime.
- Canon uses gphoto2 USB capture with card originals preserved. EOS Utility download-folder ingestion is the fallback when USB compatibility is unavailable.
- Independent streams: Canon is the benchmark/reference, never an input to phone reconstruction. Synchronization means reliable file transfer and timestamp logging, not synchronized hardware shutters.
- Bounded-resolution live stack uses geometric registration, background correction and weighted accumulation. Float TIFF output and preview PNG are downloadable. This is an engineering baseline, not evidence of camera parity.
- Remote worker is optional, authenticated and loopback-bound; use SSH or a private encrypted network. Offline field operation stays on Mac CPU.

## Work packages

1. Device agent: USB adapter, stable-folder watcher, iOS retry upload, tests.
2. Processing agent: decoding, registration/fusion, remote worker/client, synthetic correctness and auth tests.
3. UI agent: responsive console, pairing, upload, controls and actual state/error display.
4. Integration: durable session/ingest API, checksum/idempotency/limits, job queue and restart recovery; API integration tests written before implementation.
5. Delivery: Mac setup/start scripts, worker setup, self-contained iOS project, Chinese field checklist, CI and private GitHub repository.
6. Verification: run complete automated tests, inspect UI, review security/operational failure modes, disclose remaining Mac/iOS/camera hardware checks.

## Decisions

Ruling: implement the requested Mac field workflow now; retain a CPU path instead of requiring a 5090 connection. Native iOS compilation and hardware USB tests require the user's Mac and equipment.

Ruling: new private repository creation and initial upload are explicitly authorized by the user; no further publishing confirmation is required. Never include local captures, credentials or environments.

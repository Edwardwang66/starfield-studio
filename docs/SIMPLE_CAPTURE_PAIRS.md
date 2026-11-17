# One folder, two devices, aligned training pairs

This is the default English interface. You do not need StarCapture, a phone developer account, or Studio's direct camera controls.

## Update and open

In the Mac repository folder, run `git pull --ff-only`, then `bash "Setup Mac.command"` once to install HEIC support. Open `Start Local Only.command` and use the local address and access token it displays. Leave that server running; it does not open the camera in this workflow.

## Three steps

1. **Collect into one folder.** Create a folder such as `~/Pictures/StarfieldCapture/night1-field1`. Connect Canon and iPhone by USB. Use EOS Utility to take Canon photos and download them directly into this folder. Use the iPhone Camera app for Night mode; unlock/trust the Mac, then use macOS Image Capture to import selected iPhone photos into the **same folder**. AirDrop followed by moving files there is an alternative. Wait for transfers to finish. Do not overwrite existing files. EOS Utility may create dated subfolders: select the folder that actually contains the files.
2. **Scan and choose.** Enter the absolute folder path in Studio, click **Scan folder**, select the iPhone input and Canon target, and check the confirmation. Device labels come from metadata; unknown images require your manual selection. Filenames and unverified EXIF times are shown to help choose. The app does not infer pairs from transfer order. Keep one field/night in a capture folder; the generated capture group stays the same when rescanning that folder.
3. **Align & save pair.** The app copies the selected originals, registers the pair afresh, crops both to shared valid coverage, and saves everything under `training_pairs`. Inspect the phone, camera and overlay previews. Scan again after importing new photos, then select the next pair. Previously saved pairs are retained.

```text
night1-field1/
  IMG_1234.HEIC
  IMG_5678.CR3
  training_pairs/
    pair_<unique-id>/
      originals/iphone.heic   # unchanged source copy
      originals/canon.cr3    # unchanged source copy
      input.tiff            # aligned/cropped phone tensor
      target.tiff           # Canon resampled onto the phone grid
      valid_mask.png        # geometric sampling validity only
      pair.json             # group, source names/hashes, target review status
      alignment.json        # transform, crop, decoder details and residuals
      iphone-aligned.png
      canon-aligned.png
      overlay.png
```

## What happens automatically

Studio handles metadata scanning, original copying, source-change checks, star matching, shared cropping and export. It does **not** synchronize the shutters or automatically extract new photos from the iPhone. Taking both photos close together and transferring them remains your responsibility. Connecting both cables is supported as a collection arrangement, not a guarantee that two other applications can control USB simultaneously. If Image Capture interrupts Canon, finish the Canon download and quit EOS Utility before importing iPhone files; Studio can remain open. Do not use **Detect camera**, **Start capture** or the Canon reference shutter in the advanced workspace while EOS Utility owns the camera.

The folder scan is nonrecursive, limited to 200 supported photos and 256 MiB per photo. Use subfolders for separate capture groups and scan each separately. Failed registration reports an error instead of publishing a bad pair. Existing originals and successful pairs are never overwritten. One pair is processed at a time. Scanning does not feed either live stack.

## Before training

- Alignment is geometric preparation, not proof that a single Canon photo is clean ground truth. The pair is marked `unreviewed_candidate` and its dataset split is `unassigned`. Check target focus/noise, shared stars, residuals and crop before accepting it.
- Working images have a maximum long edge of **1536 pixels before cropping**. This bounded-memory version preserves full-resolution originals for future higher-resolution preparation. The final crop can be substantially smaller if common star coverage is limited.
- TIFFs are float RGB decoded values. JPEG/HEIC are rendered inputs, not calibrated sensor measurements. HEIC uses the primary 8-bit SDR image; HDR gain maps and auxiliary images are not applied. Embedded ICC profiles are converted to sRGB where available; untagged images assume sRGB. RAW decoding and rendered decoding can differ in white balance and tone. Radiometric matching and target quality selection are still required for supervised training.
- Preview PNGs use independent display stretches and must not be used as training tensors or as a fair brightness comparison. The all-valid crop mask certifies supported geometry, not star truth or target quality.
- Keep related pairs from one field/night in one dataset split. Do not randomly split patches from the same sky exposure across training and test sets. The manifest's source hashes can help detect duplicate frames across pairs.

Actual Mac USB import/capture is performed by EOS Utility and Image Capture and must be checked on your devices. Studio's automated tests cover folder preparation, authentication, decoding and alignment; they do not certify physical camera operation.

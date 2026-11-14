# Native iPhone Camera and Canon USB recovery

StarCapture is optional. Native Camera photos can serve as phone inputs for camera-supervised restoration experiments. This does not implement neural-network training or paired dataset export; the current app imports files, runs classical phone processing, and aligns a selected reference pair.

## Without an iOS app

1. Take a native Night mode photo in iPhone Camera. Keep a record of the scene, settings, timing and the corresponding Canon capture.
2. Transfer photos to the Mac using AirDrop, or import over USB using Photos/Image Capture. This is different from StarCapture's USB Personal Hotspot network transport and does not require a hotspot.
3. Preserve original files and metadata. The decoder accepts HEIC/HEIF, JPEG/PNG/TIFF and supported RAW/DNG. HEIC uses the primary 8-bit SDR image; HDR gain maps are not applied. Embedded ICC profiles are converted to sRGB where present, otherwise sRGB is assumed. These rendered inputs are not calibrated linear sensor data. The one-folder workflow keeps unmodified originals alongside each aligned pair. See [Simple capture pairs](SIMPLE_CAPTURE_PAIRS.md).
4. In Studio **Image transfers**, choose **iPhone images**, then **Import selected files**. No phone heartbeat is required for imports, research processing, or reference-pair alignment. The iPhone connectivity indicator may remain unverified: it reflects StarCapture connectivity rather than file-import success.
5. Save study labels with phone role **Native Night mode control**. After both reference files have arrived, stop acquisition/folder sync, wait for processing, and use **Align & crop reference pair**. Take/import a fresh pair after changing setup. Offline older pairs can be inspected in a separate new session.

Keep native Night mode and custom RAW capture as distinct input domains. A model trained on rendered Night mode JPEGs is not automatically validated for individual Bayer RAW frames.

## StarCapture says “no longer available”

An expired/revoked development signature is a possible cause, not a diagnosis from this message alone. Apple states that Personal Team device-installation provisioning profiles expire seven days after issuance. [Apple developer account documentation](https://developer.apple.com/help/account/basics/about-your-developer-account).

If unsent photos remain in StarCapture, keep the app installed. To restore a development installation, connect the phone to the original Xcode project, select the same signing team/bundle ID and Run again; inspect any signing error Xcode reports. Reinstalling by first deleting the app can remove its local originals/queue. Native Camera import remains available without restoring StarCapture.

## Canon Detect succeeds but capture fails with -53

`Could not claim interface 0` means gphoto2 could not acquire the camera USB interface. The generic message mentioning PTPCamera does not prove that process is the owner. Access during Detect does not reserve ownership for a later capture. Upstream documents macOS ownership/reopening problems, including when other visible camera applications are closed: [gphoto2 issue 665](https://github.com/gphoto/gphoto2/issues/665), [libgphoto2 issue 1064](https://github.com/gphoto/libgphoto2/issues/1064).

This update removes the extra `--summary` open/close immediately before capture. It still re-enumerates/selects the Canon device and verifies success by an actual downloaded file. This reduces one acquisition gap; it **does not fix or bypass macOS USB ownership**. Detect itself and separate exposures still use separate gphoto2 processes.

For a direct-mode retry: stop capture, quit EOS Utility, Image Capture, Photos and other tethering apps, reconnect the camera with a data cable, refresh Detect/current USB port and try one image. A port-change error requires selecting the freshly detected port. Do not repeatedly retry exposures automatically: capture failures can have ambiguous physical outcomes.

If -53 persists, use the existing Canon-native acquisition path:

1. Select **Use EOS Utility folder sync** in the error UI, or stop direct capture manually.
2. Open EOS Utility and choose a download folder outside Studio's data directory.
3. In **Sync from a folder**, select **Canon**, enter exactly that folder, and select **Start sync** before taking the next photo.
4. Trigger capture in EOS Utility. Studio watches newly completed files and continues import/stacking. For already-downloaded files use **Import selected files** instead.
5. To align a pair, stop folder sync and wait for the queue. Original files remain preserved. Do not select direct **Detect camera** or **Start capture** while EOS Utility controls Canon.

The phone can independently use native Camera plus AirDrop/manual import. This avoids requiring StarCapture and avoids asking gphoto2 to compete with EOS Utility.

**Check USB & export diagnostics** now includes macOS version, the failed driver operation and USB-error classification, plus an allowlisted list of running photo-service/app names. Process presence is not proof of USB ownership. No process is killed, no privileged command is run, and unrelated process names/arguments are not exported. Physical recovery must be verified on the user's Mac.

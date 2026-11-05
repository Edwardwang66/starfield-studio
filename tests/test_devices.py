"""Device boundary tests run without a camera, USB drivers or gphoto2."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from starfield.devices import CanonCapture, StableFolderWatcher


class WatcherTests(unittest.TestCase):
    def test_waits_for_complete_file_and_delivers_only_once(self):
        with tempfile.TemporaryDirectory() as directory:
            received = []
            watcher = StableFolderWatcher(stable_seconds=0.04, poll_seconds=0.01)
            watcher.start(directory, received.append)
            path = Path(directory) / "image.CR3"
            path.write_bytes(b"partial")
            time.sleep(0.02)
            path.write_bytes(b"complete file")
            time.sleep(0.02)
            self.assertEqual(received, [])
            time.sleep(0.10)
            watcher.stop()
            self.assertEqual(received, [path.resolve()])

    def test_ignores_existing_and_partial_files_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "old.dng").write_bytes(b"old")
            received = []
            watcher = StableFolderWatcher(stable_seconds=0.02, poll_seconds=0.01)
            watcher.start(directory, received.append)
            (Path(directory) / "new.CR3.part").write_bytes(b"upload")
            time.sleep(0.08)
            watcher.stop()
            self.assertEqual(received, [])

    def test_retries_failed_ingestion_without_losing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            def accept(path):
                calls.append(path)
                if len(calls) == 1:
                    raise OSError("temporary downstream failure")
            watcher = StableFolderWatcher(stable_seconds=0.02, poll_seconds=0.01)
            watcher.start(directory, accept)
            (Path(directory) / "new.dng").write_bytes(b"raw")
            time.sleep(0.12)
            watcher.stop()
            self.assertEqual(len(calls), 2)
            self.assertEqual(watcher.status()["frames"], 1)


class FakeProcess:
    commands = []
    returncode = 0
    def __init__(self, args, **kwargs):
        self.commands.append((args, kwargs))
        self.args = args
    def communicate(self, timeout=None):
        if "--auto-detect" in self.args:
            return ("Model                          Port\n----------------------------------------------------------\nCanon EOS R5 Mark II            usb:001,002\n", "")
        output = self.args[self.args.index("--filename") + 1].replace("%C", "cr3")
        Path(output).write_bytes(b"camera raw")
        return ("Downloaded", "")
    def poll(self):
        return self.returncode
    def terminate(self):
        pass
    def kill(self):
        pass


class CanonTests(unittest.TestCase):
    @patch("starfield.devices.shutil.which", return_value="/opt/homebrew/bin/gphoto2")
    def test_driver_failure_is_reported_and_does_not_claim_a_frame(self, _which):
        class FailingProcess(FakeProcess):
            returncode = 1
            def communicate(self, timeout=None):
                return "", "Could not claim USB device; close EOS Utility"
        with tempfile.TemporaryDirectory() as directory, patch("starfield.devices.subprocess.Popen", FailingProcess):
            camera = CanonCapture()
            camera.start(directory, lambda _: self.fail("failed capture delivered a file"), frames=1)
            deadline = time.monotonic() + 2
            while camera.status()["running"] and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(camera.status()["state"], "error")
            self.assertEqual(camera.status()["frames"], 0)
            self.assertIn("USB", camera.status()["error"])

    @patch("starfield.devices.shutil.which", return_value="/opt/homebrew/bin/gphoto2")
    @patch("starfield.devices.subprocess.Popen", FakeProcess)
    def test_detection_and_capture_preserve_card_and_no_shell(self, _which):
        FakeProcess.commands = []
        camera = CanonCapture()
        self.assertEqual(camera.detect(), ["Canon EOS R5 Mark II            usb:001,002"])
        with tempfile.TemporaryDirectory(prefix="camera path ") as directory:
            frames = []
            camera.start(directory, frames.append, frames=1, interval_seconds=0)
            deadline = time.monotonic() + 2
            while camera.status()["running"] and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(len(frames), 1)
            self.assertTrue(frames[0].is_file())
            self.assertEqual(camera.status()["frames"], 1)
        args, kwargs = FakeProcess.commands[-1]
        self.assertIn("--keep", args)
        self.assertIn("--capture-image-and-download", args)
        self.assertNotIn("--delete-all-files", args)
        self.assertFalse(kwargs.get("shell", False))

    @patch("starfield.devices.shutil.which", return_value=None)
    def test_missing_driver_reports_actionable_error(self, _which):
        camera = CanonCapture()
        with self.assertRaisesRegex(RuntimeError, "gphoto2"):
            camera.detect()

    def test_invalid_counts_rejected_before_start(self):
        camera = CanonCapture()
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                camera.start(directory, lambda path: None, frames=-1)

    def test_invalid_timeout_and_watch_intervals_rejected(self):
        with self.assertRaises(ValueError):
            CanonCapture(timeout_seconds=0)
        with self.assertRaises(ValueError):
            StableFolderWatcher(poll_seconds=float("nan"))


if __name__ == "__main__":
    unittest.main()

"""Device boundary tests run without a camera, USB drivers or gphoto2."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from starfield.devices import CanonCapture, StableFolderWatcher


class WatcherTests(unittest.TestCase):
    def run_scans(self, directory, steps, on_file):
        """Advance scans and logical time together; OS scheduling cannot age files.

        The real scan/stat implementation and background loop still execute.
        Only scan-boundary file mutations and the adapter's clock are controlled.
        The join timeout is a deadlock guard, not a file-settling deadline.
        """
        watcher = StableFolderWatcher(stable_seconds=20, poll_seconds=0.001)
        real_scan = watcher._scan
        clock = SimpleNamespace(now=0)
        calls = 0

        def scripted_scan(root):
            nonlocal calls
            calls += 1
            if calls == 1:
                # start() takes a baseline on the calling thread.
                return real_scan(root)
            index = calls - 2
            timestamp, mutate = steps[index]
            clock.now = timestamp
            if mutate is not None:
                mutate()
            if index == len(steps) - 1:
                # Complete this final observation, then leave the polling loop.
                watcher._stop.set()
            return real_scan(root)

        adapter_time = SimpleNamespace(monotonic=lambda: clock.now)
        with patch.object(watcher, "_scan", side_effect=scripted_scan), patch("starfield.devices.time", adapter_time):
            try:
                watcher.start(directory, lambda path: on_file(path, clock.now))
                watcher._thread.join(timeout=10)
                self.assertFalse(watcher._thread.is_alive(), "watcher did not finish scripted scans")
                self.assertIsNone(watcher.status()["error"], watcher.status())
            finally:
                watcher.stop()
        self.assertEqual(calls, len(steps) + 1)
        return watcher

    def test_waits_for_complete_file_and_delivers_only_once(self):
        with tempfile.TemporaryDirectory() as directory:
            received = []
            path = Path(directory) / "image.CR3"
            self.run_scans(directory, [
                (100, lambda: path.write_bytes(b"partial")),
                (110, None),
                # Signature change resets the 20-second settling interval.
                (119, lambda: path.write_bytes(b"complete file")),
                (130, None),
                (141, None),
                # A much later scan must not redeliver the same signature.
                (500, None),
            ], lambda file, timestamp: received.append((file, file.read_bytes(), timestamp)))
            self.assertEqual(received, [(path.resolve(), b"complete file", 141)])

    def test_ignores_existing_and_partial_files_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "old.dng").write_bytes(b"old")
            received = []
            self.run_scans(directory, [
                (0, lambda: (Path(directory) / "new.CR3.part").write_bytes(b"upload")),
                (100, None),
                (500, None),
            ], lambda path, _: received.append(path))
            self.assertEqual(received, [])

    def test_retries_failed_ingestion_without_losing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            def accept(path, timestamp):
                calls.append((path, timestamp))
                if len(calls) == 1:
                    raise OSError("temporary downstream failure")
            path = Path(directory) / "new.dng"
            watcher = self.run_scans(directory, [
                (0, lambda: path.write_bytes(b"raw")),
                (21, None),
                (30, None),
                (42, None),
                (100, None),
            ], accept)
            self.assertEqual(calls, [(path.resolve(), 21), (path.resolve(), 42)])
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
        if "--summary" in self.args:
            return ("Camera summary", "")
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
        self.assertEqual(args[args.index('--port') + 1], 'usb:001,002')

    @patch('starfield.devices.shutil.which', return_value='/opt/homebrew/bin/gphoto2')
    def test_two_devices_selects_canon_not_phone(self, _which):
        camera = CanonCapture()
        commands = []
        def run(args, timeout):
            commands.append(args)
            if '--auto-detect' in args:
                return 'Apple iPhone usb:001,001\nCanon EOS R5 Mark II usb:001,002\n'
            return 'Camera summary'
        with patch.object(camera, '_run', side_effect=run):
            camera.detect()
        assert camera.status()['state'] == 'ready'
        assert camera.status()['selected_port'] == 'usb:001,002'
        assert commands[-1][commands[-1].index('--port')+1] == 'usb:001,002'

    @patch('starfield.devices.shutil.which', return_value='/opt/homebrew/bin/gphoto2')
    def test_enumeration_is_not_control_and_multiple_canons_require_selection(self, _which):
        camera = CanonCapture()
        with patch.object(camera, '_run', side_effect=['Canon EOS R5 usb:001,002', RuntimeError('Could not claim USB device')]):
            with self.assertRaisesRegex(RuntimeError, 'USB'):
                camera.detect()
        assert camera.status()['state'] == 'error'
        assert len(camera.status()['devices']) == 1
        with patch.object(camera, '_run', return_value='Canon A usb:001,002\nCanon B usb:001,003') as run:
            camera.detect()
            assert camera.status()['state'] == 'selection_required'
            assert run.call_count == 1
            with self.assertRaisesRegex(RuntimeError, 'Select'):
                camera.detect('usb:001,999')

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

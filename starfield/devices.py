"""Bounded acquisition adapters. Device support must be verified on the field Mac.

EOS Utility and gphoto2 must not own the USB camera simultaneously. A successful
download is delivered only after the gphoto2 process closes; watched files must
remain unchanged for a settling interval. The caller owns hashing and storage.
"""
from __future__ import annotations

import math
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

IMAGE_SUFFIXES = {".cr3", ".cr2", ".dng", ".tif", ".tiff", ".jpg", ".jpeg", ".png", ".heic", ".heif"}
FileCallback = Callable[[Path], None]


class _Adapter:
    def __init__(self):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = {"running": False, "state": "idle", "frames": 0, "error": None, "last_file": None}

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def _update(self, **values):
        with self._lock:
            self._state.update(values)

    def stop(self):
        self._stop.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=3)
        # Do not claim stopped while an ingestion callback is still running.
        if not thread or not thread.is_alive():
            self._update(running=False, state="stopped", message=None)

    def _prepare(self, directory, callback):
        if not callable(callback):
            raise TypeError("on_file must be callable")
        directory = Path(directory).expanduser().resolve()
        with self._lock:
            if self._state["running"] or (self._thread and self._thread.is_alive()):
                raise RuntimeError("Acquisition already running; stop it before changing sessions.")
            directory.mkdir(parents=True, exist_ok=True)
            self._stop.clear()
            self._update(running=True, state="running", error=None, frames=0, last_file=None)
        return directory

    def _delivered(self, path):
        with self._lock:
            self._state.update(frames=self._state["frames"] + 1, last_file=str(path), error=None)


class StableFolderWatcher(_Adapter):
    """Watch newly completed files in one folder, not its subdirectories.

    Default excludes files already present when monitoring begins, preventing
    accidental mixing of an older session. Set include_existing=True to import.
    No filesystem watcher can prove a producer has finished: EOS Utility must
    finish each file without pauses exceeding stable_seconds (default 2 s).
    """
    def __init__(self, stable_seconds=2.0, poll_seconds=0.5):
        super().__init__()
        if not math.isfinite(stable_seconds) or not math.isfinite(poll_seconds) or stable_seconds < 0 or poll_seconds <= 0:
            raise ValueError("Invalid watcher interval")
        self.stable_seconds = stable_seconds
        self.poll_seconds = poll_seconds

    @staticmethod
    def _scan(directory):
        result = {}
        for path in directory.iterdir():
            try:
                if path.suffix.lower() not in IMAGE_SUFFIXES or path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                if stat.st_size:
                    result[path] = (stat.st_size, stat.st_mtime_ns)
            except OSError:
                continue
        return result

    def start(self, path, on_file: FileCallback, *, include_existing=False):
        directory = self._prepare(path, on_file)
        try:
            seen = {} if include_existing else self._scan(directory)
        except OSError:
            self._update(running=False, state="error")
            raise
        self._update(directory=str(directory))

        def work():
            pending = {}
            try:
                while not self._stop.is_set():
                    snapshot = self._scan(directory)
                    now = time.monotonic()
                    for candidate, signature in snapshot.items():
                        if seen.get(candidate) == signature:
                            continue
                        previous = pending.get(candidate)
                        if previous is None or previous[0] != signature:
                            pending[candidate] = (signature, now)
                            continue
                        if now - previous[1] < self.stable_seconds:
                            continue
                        try:
                            on_file(candidate)
                        except Exception as error:
                            self._update(error=f"Import retry: {error}")
                            pending[candidate] = (signature, now)
                        else:
                            seen[candidate] = signature
                            pending.pop(candidate, None)
                            self._delivered(candidate)
                    pending = {p: v for p, v in pending.items() if p in snapshot}
                    self._stop.wait(self.poll_seconds)
            except Exception as error:
                self._update(error=str(error), state="error")
            finally:
                self._update(running=False)
        self._thread = threading.Thread(target=work, name="starfield-folder", daemon=True)
        self._thread.start()


class CanonCapture(_Adapter):
    """gphoto2 tethering; settings remain those selected on the camera.

    frames=0 runs until stopped. interval_seconds is the gap AFTER download.
    Each gphoto2 process has a bounded timeout; no shell or destructive camera
    commands are used. --keep requests no camera-side deletion; whether a shot
    is written to a card depends on the camera's capture-target setting.
    """
    def __init__(self, timeout_seconds=180):
        super().__init__()
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.timeout_seconds = timeout_seconds
        self._process = None

    @staticmethod
    def _executable():
        executable = shutil.which("gphoto2")
        if not executable and platform.system() == 'Darwin':
            executable = next((p for p in ('/opt/homebrew/bin/gphoto2', '/usr/local/bin/gphoto2')
                               if Path(p).is_file() and os.access(p, os.X_OK)), None)
        if not executable:
            raise RuntimeError("gphoto2 is not installed. On Mac run brew install gphoto2, or use the EOS Utility watched folder.")
        return executable

    def _run(self, args, timeout):
        operation = ('capture' if '--capture-image-and-download' in args else
                     'probe' if '--summary' in args else 'discover' if '--auto-detect' in args else 'driver')
        self._update(last_operation=operation, error_code=None)
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   shell=False, env={**os.environ, 'LC_ALL': 'C'}, encoding='utf-8', errors='replace')
        with self._lock:
            self._process = process
        try:
            output, error = process.communicate(timeout=timeout)
            if process.returncode:
                raw = '\n'.join(part.strip() for part in (error, output) if part and part.strip()) or 'gphoto2 failed'
                detail = raw[-1500:]
                claim = any(term in raw.lower() for term in ('could not claim', 'claim interface', '-53', 'device or resource busy'))
                self._update(error_code='usb_claim' if claim else 'camera_command')
                if claim:
                    detail += ('\nUSB access failed; this message does not identify which process owns the camera. '
                               'A successful Detect only verifies access at that instant. macOS may reclaim the device before capture. '
                               'Stop capture, quit EOS Utility / Image Capture / Photos and other tethering apps, reconnect the camera, '
                               'then refresh Detect and its USB port. If it persists, use EOS Utility to capture/download and Studio '
                               'Sync from a folder to receive images. Do not run direct capture alongside EOS Utility.')
                raise RuntimeError(detail)
            return output
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError("Camera transfer timed out; check USB, camera sleep and EOS Utility ownership.")
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None

    def _discover(self, executable):
        output = self._run([executable, '--auto-detect'], 15)
        devices = []
        for line in output.splitlines():
            match = re.fullmatch(r'\s*(.+?)\s+(usb:\d+,\d+)\s*', line)
            if match:
                model, port = match.groups()
                devices.append({'model': model, 'port': port, 'canon': 'canon' in model.lower(), 'label': line.strip()})
        self._update(devices=devices, selected_port=None)
        return devices

    @staticmethod
    def _select(devices, port=None):
        if port and not any(d['canon'] and d['port'] == port for d in devices):
            raise RuntimeError('USB port changed or disappeared. Select a current Canon port after Detect camera; do not reuse a port from before reconnecting.')
        candidates = [d for d in devices if d['canon'] and (not port or d['port'] == port)]
        if len(candidates) != 1:
            raise RuntimeError('Select one detected Canon USB port. No unique Canon was selected. Check the data cable, power, and USB mode: Photo Import/Remote Control. If macOS sees the camera but the driver does not, update gphoto2/libgphoto2 or use EOS Utility folder sync.')
        return candidates[0]

    def _probe(self, executable, device):
        self._run([executable, '--port', device['port'], '--camera', device['model'], '--summary'], 20)
        self._update(selected_port=device['port'], model=device['model'], state='ready',
                     checked_at=time.time(), message='Canon control verified. Capture one test frame to check transfer.')

    def detect(self, port=None) -> list[str]:
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Stop capture before detecting devices.")
            self._update(running=True, state="detecting", error=None)
        try:
            executable = self._executable()
            devices = self._discover(executable)
            canons = [d for d in devices if d['canon']]
            if len(canons) > 1 and not port:
                self._update(state='selection_required', message='Multiple Canon cameras found. Select a USB port and verify again.')
            else:
                self._probe(executable, self._select(devices, port))
            return [d['label'] for d in devices]
        except Exception as error:
            self._update(state="error", error=str(error))
            raise
        finally:
            self._update(running=False)

    def start(self, output_dir, on_file: FileCallback, interval_seconds=1.0, frames=0, port=None):
        if not isinstance(frames, int) or isinstance(frames, bool) or frames < 0:
            raise ValueError("frames must be a nonnegative integer")
        if not math.isfinite(interval_seconds) or interval_seconds < 0:
            raise ValueError("interval_seconds must be nonnegative")
        executable = self._executable()
        directory = self._prepare(output_dir, on_file)
        self._update(directory=str(directory))

        def work():
            count = 0
            try:
                device = self._select(self._discover(executable), port)
                # Do not claim/release USB in a separate --summary process here.
                # A probe cannot reserve ownership for the following capture.
                self._update(selected_port=device['port'], model=device['model'], checked_at=None,
                             state='connecting', message='Opening Canon for capture; transfer is not verified yet.')
                while not self._stop.is_set() and (frames == 0 or count < frames):
                    # %C preserves camera-provided extension; %n disambiguates RAW+JPEG.
                    prefix = f"canon_{uuid.uuid4().hex}"
                    target = directory / f"{prefix}_%n.%C"
                    self._run([executable, '--port', device['port'], '--camera', device['model'],
                               "--capture-image-and-download", "--keep", "--filename", str(target)], self.timeout_seconds)
                    downloaded = sorted(p for p in directory.glob(prefix + "_*") if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file() and p.stat().st_size)
                    if not downloaded:
                        raise RuntimeError("Camera reported success but no supported file was downloaded.")
                    self._update(state='capturing', checked_at=time.time(), message='Canon capture and download verified.')
                    for path in downloaded:
                        on_file(path)
                        self._delivered(path)
                    count += 1
                    if frames == 0 or count < frames:
                        self._stop.wait(interval_seconds)
                self._update(state="stopped" if self._stop.is_set() else "complete", message=None)
            except Exception as error:
                if self._stop.is_set():
                    self._update(state="stopped")
                else:
                    self._update(state="error", error=str(error))
            finally:
                self._update(running=False)
        self._thread = threading.Thread(target=work, name="starfield-canon", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        with self._lock:
            process = self._process
        if process and process.poll() is None:
            process.terminate()
            # Only the acquisition thread may consume process stdout/stderr.
            if self._thread:
                self._thread.join(timeout=2)
            if process.poll() is None:
                process.kill()
        super().stop()

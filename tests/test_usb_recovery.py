from types import SimpleNamespace
from unittest.mock import patch

import pytest

from starfield.devices import CanonCapture
from starfield.diagnostics import connection_diagnostics


CLAIM = "Could not claim interface 0 (No such file or directory). MacOS PTPCamera service. Error (-53: Could not claim the USB device)"


def test_claim_failure_has_recovery_and_preserves_uncertain_cause():
    camera = CanonCapture()
    process = SimpleNamespace(returncode=1, communicate=lambda **kw: ('', CLAIM))
    with patch('starfield.devices.subprocess.Popen', return_value=process):
        with pytest.raises(RuntimeError) as caught:
            camera._run(['gphoto2', '--capture-image-and-download'], 3)
    assert 'does not identify which process' in str(caught.value)
    assert camera.status()['error_code'] == 'usb_claim'
    assert camera.status()['last_operation'] == 'capture'
    assert 'EOS Utility' in str(caught.value)
    assert 'Sync from a folder' in str(caught.value)


def test_stale_explicit_port_prompts_rescan_without_selecting_another_camera():
    with pytest.raises(RuntimeError, match='USB port changed or disappeared'):
        CanonCapture._select([{'canon':True, 'port':'usb:002,005', 'model':'Canon R5 II'}], 'usb:002,004')


def test_mac_diagnostics_only_exports_known_process_names():
    def run(args, **kwargs):
        assert 'sudo' not in args and 'killall' not in args
        if args[0] == '/bin/ps':
            assert args == ['/bin/ps', '-axo', 'comm=']
            return SimpleNamespace(returncode=0, stdout='/System/Library/ptpcamerad\n/Applications/EOS Utility.app/Contents/MacOS/EOS Utility\n/Users/private/secret-program\n', stderr='')
        if '--version' in args:
            return SimpleNamespace(returncode=0, stdout='gphoto2 test', stderr='')
        import plistlib
        return SimpleNamespace(returncode=0, stdout=plistlib.dumps([]))
    with patch('starfield.diagnostics.platform.system', return_value='Darwin'), \
         patch('starfield.diagnostics.platform.machine', return_value='arm64'), \
         patch('starfield.diagnostics.platform.mac_ver', return_value=('15.1', (), 'arm64')), \
         patch.object(CanonCapture, '_executable', return_value='/opt/homebrew/bin/gphoto2'), \
         patch('starfield.diagnostics.subprocess.run', side_effect=run):
        report = connection_diagnostics()
    assert report['macos_version'] == '15.1'
    assert report['camera_processes']['status'] == 'ok'
    assert report['camera_processes']['names'] == ['EOS Utility', 'ptpcamerad']
    assert report['camera_processes']['proves_usb_ownership'] is False
    assert '/Users/private' not in str(report) and 'secret-program' not in str(report)


def test_capture_does_not_open_and_release_camera_for_redundant_summary(tmp_path):
    camera = CanonCapture()
    commands = []
    def run(args, timeout):
        commands.append(args)
        if '--auto-detect' in args:
            return 'Canon EOS R5 Mark II usb:001,002'
        if '--summary' in args:
            raise RuntimeError('An extra control session must not precede capture')
        from pathlib import Path
        target = args[args.index('--filename')+1].replace('%n', '1').replace('%C', 'cr3')
        Path(target).write_bytes(b'raw-test')
        return 'Downloaded'
    files = []
    with patch.object(camera, '_executable', return_value='gphoto2'), patch.object(camera, '_run', side_effect=run):
        camera.start(tmp_path, files.append, frames=1, interval_seconds=0)
        camera._thread.join(5)
    assert camera.status()['state'] == 'complete', camera.status()
    assert len(files) == 1
    assert not any('--summary' in args for args in commands)
    assert camera.status()['checked_at'] is not None

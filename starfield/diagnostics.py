"""Read-only diagnostics; no credentials, photos or USB serial numbers.

The driver executable location is included to diagnose Homebrew/PATH problems.
"""
import os
import platform
import plistlib
import subprocess
from pathlib import PurePosixPath

from .devices import CanonCapture


def connection_diagnostics():
    report = {'platform': platform.system(), 'architecture': platform.machine(),
              'usb_devices': [], 'usb_inventory_status': 'unsupported', 'driver': {},
              'camera_processes': {'status': 'unsupported', 'names': [], 'proves_usb_ownership': False},
              'checks': [
                  'Canon: Choose USB connection app → Photo Import/Remote Control.',
                  'Use a USB data cable; connect Canon directly to the Mac for diagnosis.',
                  'Direct mode: quit EOS Utility / Image Capture before probing.',
                  'Folder mode: let EOS Utility own Canon; do not start direct capture.',
                  'iPhone: trust Mac, allow Local Network, keep StarCapture foreground.',
                  'iPhone USB transfer needs Personal Hotspot, not just a charging connection.',
                  'A heartbeat is not a photo receipt; test one frame from each device.']}
    env = {**os.environ, 'LC_ALL': 'C'}
    try:
        executable = CanonCapture._executable()
        result = subprocess.run([executable, '--version'], capture_output=True, text=True,
                                timeout=8, env=env, encoding='utf-8', errors='replace', check=False)
        report['driver'] = {'executable': executable, 'returncode': result.returncode,
                            'version': (result.stdout or result.stderr)[:2000]}
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        report['driver'] = {'error': str(error)}
    if platform.system() == 'Darwin':
        report['macos_version'] = platform.mac_ver()[0]
        try:
            processes = subprocess.run(['/bin/ps', '-axo', 'comm='], capture_output=True, text=True,
                                       timeout=5, check=False, env=env, encoding='utf-8', errors='replace')
            known = {'ptpcamera': 'PTPCamera', 'ptpcamerad': 'ptpcamerad', 'eosutility': 'EOS Utility',
                     'eosutility3': 'EOS Utility 3', 'eosutilitylauncher': 'EOS Utility Launcher',
                     'imagecapture': 'Image Capture', 'photos': 'Photos', 'preview': 'Preview',
                     'adobelightroomclassic': 'Adobe Lightroom Classic', 'captureone': 'Capture One'}
            names = {known[key] for line in processes.stdout.splitlines()
                     if (key := PurePosixPath(line.strip()).name.lower().replace(' ', '')) in known}
            report['camera_processes'] = {'status': 'ok' if processes.returncode == 0 else 'error',
                                          'names': sorted(names), 'proves_usb_ownership': False}
        except (OSError, subprocess.SubprocessError):
            report['camera_processes']['status'] = 'error'
        try:
            result = subprocess.run(['/usr/sbin/ioreg', '-a', '-p', 'IOUSB', '-l'],
                                    capture_output=True, timeout=10, check=True)
            entries = plistlib.loads(result.stdout)
            def visit(node):
                if isinstance(node, list):
                    for child in node:
                        visit(child)
                elif isinstance(node, dict):
                    name = node.get('USB Product Name')
                    vendor = node.get('idVendor')
                    if name and (vendor in (0x04a9, 0x05ac) or any(s in str(name).lower() for s in ('canon', 'iphone'))):
                        report['usb_devices'].append({'product': str(name), 'vendor_id': vendor})
                    visit(node.get('IORegistryEntryChildren', []))
            visit(entries)
            report['usb_inventory_status'] = 'ok'
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            report['usb_inventory_status'] = 'error'
            report['usb_error'] = str(error)
    return report

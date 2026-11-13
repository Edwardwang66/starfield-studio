"""Read-only discovery of Apple's iPhone USB Personal Hotspot interface."""
import ipaddress
import os
import platform
import re
import subprocess


def detect_usb_network(port=8765):
    if platform.system() != 'Darwin':
        return {'state': 'unsupported', 'candidates': [], 'message': 'USB network discovery is available on macOS only.'}
    try:
        output = subprocess.run(['/usr/sbin/networksetup', '-listallhardwareports'],
                                capture_output=True, text=True, timeout=3, check=True,
                                env={**os.environ, 'LC_ALL': 'C'}).stdout
        interfaces = []
        for block in re.split(r'\n\s*\n', output):
            if re.search(r'Hardware Port:.*(?:iPhone|iPad).*USB', block, re.I):
                match = re.search(r'^Device:\s*(en\d+)\s*$', block, re.M)
                if match and match[1] not in interfaces:
                    interfaces.append(match[1])
        candidates = []
        for interface in interfaces[:4]:
            config = subprocess.run(['/sbin/ifconfig', interface], capture_output=True,
                                    text=True, timeout=3, check=True).stdout
            if 'status: inactive' in config or not re.search(r'flags=\d+<[^>]*\bUP\b', config):
                continue
            for address in re.findall(r'\binet\s+(\d+\.\d+\.\d+\.\d+)\b', config):
                ip = ipaddress.ip_address(address)
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    candidates.append({'interface': interface, 'address': address,
                                       'url': f'http://{address}:{int(port)}'})
        return {'state': 'available' if candidates else 'disconnected', 'candidates': candidates,
                'message': 'USB network address found. Turn off Wi-Fi and send a test frame to verify the wired route.' if candidates else
                'No active iPhone USB network found. Connect a data cable, trust this Mac, and enable Personal Hotspot. Check that iPhone USB is connected in macOS Network settings.'}
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {'state': 'error', 'candidates': [], 'message': f'USB network discovery failed ({type(exc).__name__}). Check the iPhone USB IP address in macOS Network settings.'}

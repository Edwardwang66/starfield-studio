"""Read-only discovery of Apple's iPhone USB Personal Hotspot interface."""
import ipaddress
import os
import platform
import re
import subprocess


def detect_usb_network(port=8765):
    if platform.system() != 'Darwin':
        return {'state': 'unsupported', 'candidates': [], 'message': 'USB 网卡检测需要在 Mac 上运行。'}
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
                'message': '检测到 USB 网络地址；请关闭 Wi-Fi 试传确认有线路径。' if candidates else
                '未发现可用的 iPhone USB 网络。连接数据线、信任 Mac，并启用个人热点；在 Mac 系统设置的网络中确认 iPhone USB 已连接。'}
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {'state': 'error', 'candidates': [], 'message': f'USB 网络检测失败：{type(exc).__name__}。请在 Mac 网络设置查看 iPhone USB 的 IP 地址。'}

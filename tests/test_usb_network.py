import subprocess
from unittest.mock import patch

from starfield.usb_network import detect_usb_network

PORTS = '''Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 00:00:00:00:00:01

Hardware Port: iPhone USB
Device: en7
Ethernet Address: 00:00:00:00:00:02
'''


def test_usb_uses_mac_interface_address_not_guessed_phone_gateway():
    def run(argv, **kwargs):
        assert kwargs['timeout'] <= 3
        if argv[-1] == '-listallhardwareports':
            return subprocess.CompletedProcess(argv, 0, PORTS, '')
        assert argv == ['/sbin/ifconfig', 'en7']
        return subprocess.CompletedProcess(argv, 0, 'en7: flags=8863<UP,BROADCAST>\n inet 172.20.10.5 netmask 0xfffffff0\n status: active', '')
    with patch('starfield.usb_network.platform.system', return_value='Darwin'), patch('starfield.usb_network.subprocess.run', side_effect=run):
        result = detect_usb_network(8765)
    assert result['state'] == 'available'
    assert result['candidates'][0]['url'] == 'http://172.20.10.5:8765'
    assert result['candidates'][0]['interface'] == 'en7'


def test_usb_no_address_and_inactive_interfaces_are_not_connected():
    for output in ('en7: flags=0\n', 'en7: flags=1<UP>\n inet 172.20.10.5\n status: inactive'):
        with patch('starfield.usb_network.platform.system', return_value='Darwin'), patch('starfield.usb_network.subprocess.run', side_effect=[subprocess.CompletedProcess([], 0, PORTS, ''), subprocess.CompletedProcess([], 0, output, '')]):
            assert detect_usb_network()['candidates'] == []


def test_discovery_failure_and_unsupported_host_are_explicit():
    with patch('starfield.usb_network.platform.system', return_value='Windows'):
        assert detect_usb_network()['state'] == 'unsupported'
    with patch('starfield.usb_network.platform.system', return_value='Darwin'), patch('starfield.usb_network.subprocess.run', side_effect=subprocess.TimeoutExpired('networksetup', 3)):
        assert detect_usb_network()['state'] == 'error'


def test_wifi_is_not_mislabeled_as_usb():
    with patch('starfield.usb_network.platform.system', return_value='Darwin'), patch('starfield.usb_network.subprocess.run', return_value=subprocess.CompletedProcess([], 0, PORTS.split('Hardware Port: iPhone')[0], '')):
        assert detect_usb_network()['state'] == 'disconnected'

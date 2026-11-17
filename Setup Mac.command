#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3.12 >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install python@3.12
  else
    echo 'Install Python 3.12 from python.org, or install Homebrew then: brew install python@3.12'
    exit 1
  fi
fi
if command -v brew >/dev/null 2>&1 && ! command -v gphoto2 >/dev/null 2>&1; then
  brew install gphoto2
fi
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-deps -e .
chmod +x 'Setup Mac.command' 'Start Studio.command' 'Start Local Only.command'
.venv/bin/python -m pytest tests/test_server.py tests/test_processing.py tests/test_devices.py tests/test_research.py tests/test_alignment.py tests/test_alignment_api.py tests/test_pairs.py tests/test_pairs_api.py -q
if command -v gphoto2 >/dev/null 2>&1; then
  gphoto2 --version
else
  echo 'Canon direct USB driver missing: install gphoto2 or use EOS Utility folder sync.'
fi
echo 'Hardware is not tested by setup. Set Canon USB mode to Photo Import/Remote Control; run device diagnostics and one-frame transfers in the UI.'
echo 'Ready. Double-click Start Studio.command for iPhone LAN uploads, or Start Local Only.command for offline imports.'

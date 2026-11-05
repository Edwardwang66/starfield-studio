#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then bash 'Setup Mac.command'; fi
echo 'Opening local UI. Copy the access token printed below into the login panel.'
(sleep 2; open http://127.0.0.1:8765) &
exec .venv/bin/python -m starfield --host 0.0.0.0

#!/bin/sh
cd "$(dirname "$0")" || exit 1
PYTHON=${PYTHON:-python3}
pkill -f "$PYTHON -u server.py" 2>/dev/null
sleep 1
setsid nohup "$PYTHON" -u server.py > panel.log 2>&1 < /dev/null &
sleep 2
pgrep -af "server.py" || echo "start failed, see panel.log"

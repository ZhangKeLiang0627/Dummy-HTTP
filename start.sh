#!/bin/sh
cd "$(dirname "$0")" || exit 1
pkill -f 'python3 -u server.py' 2>/dev/null
sleep 1
setsid nohup /home/hugokkl/miniconda3/bin/python3 -u server.py > panel.log 2>&1 < /dev/null &
sleep 2
pgrep -af 'python3 -u server.py' || echo "start failed, see panel.log"

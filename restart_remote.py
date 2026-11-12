import os
import sys
import time

import paramiko

ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'panel_vm.env')


def loadVmEnv():
    if not os.path.exists(ENV_FILE):
        return
    with open(ENV_FILE, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip())


loadVmEnv()

HOST = os.environ.get('DUMMY_VM_HOST', '192.168.28.130')
USER = os.environ.get('DUMMY_VM_USER', 'hugokkl')
PASSWORD = os.environ.get('DUMMY_VM_PASSWORD', '')
REMOTE_DIR = os.environ.get('DUMMY_VM_PANEL_DIR', '/mnt/share/MyWorkSpace/tmp/Dummy V2任同学整理/1.Dummy V2任同学整理/3.Software/CLI-Tool/panel')
PYTHON = os.environ.get('DUMMY_VM_PYTHON', '/home/hugokkl/miniconda3/bin/python3')


def run(client, command):
    stdin, stdout, stderr = client.exec_command(command, timeout=40)
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    code = stdout.channel.recv_exit_status()
    return code, out, err


def main():
    if not PASSWORD:
        sys.exit('DUMMY_VM_PASSWORD 未设置：写进 panel_vm.env 或导出环境变量')
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASSWORD, timeout=15)

    code, out, err = run(client, 'ls -la "%s"' % REMOTE_DIR)
    print('--- dir ---')
    print(out, err)

    run(client, 'pkill -f "panel/server.py" || true')
    kill_by_port = ('PIDS=$(ss -ltnp 2>/dev/null | grep ":8770" | grep -o "pid=[0-9]*" | cut -d= -f2 | sort -u);'
                    ' for p in $PIDS; do echo "killing $p"; kill $p; done; sleep 1.5;'
                    ' ss -ltnp 2>/dev/null | grep ":8770" || echo "port free"')
    code, out, err = run(client, kill_by_port)
    print('--- kill ---')
    print(out, err)

    launch = ('cd "%s" && setsid nohup %s server.py > panel.log 2>&1 < /dev/null & sleep 2; echo LAUNCHED'
              % (REMOTE_DIR, PYTHON))
    code, out, err = run(client, launch)
    print('--- launch ---')
    print(out, err)

    code, out, err = run(client, 'sleep 2; cat "%s/panel.log"; echo "--- ps ---"; pgrep -af "panel/server.py"' % REMOTE_DIR)
    print('--- log / ps ---')
    print(out, err)

    code, out, err = run(client, 'curl -s -m 5 http://127.0.0.1:8770/api/state | head -c 400')
    print('--- api ---')
    print(out, err)
    client.close()


if __name__ == '__main__':
    main()

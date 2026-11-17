import json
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

LOCAL = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get('DUMMY_VM_HOST', '192.168.28.130')
USER = os.environ.get('DUMMY_VM_USER', 'hugokkl')
PASSWORD = os.environ.get('DUMMY_VM_PASSWORD', '')
REMOTE_DIR = os.environ.get('DUMMY_VM_PANEL_DIR', '/mnt/share/MyWorkSpace/tmp/Dummy V2任同学整理/1.Dummy V2任同学整理/3.Software/CLI-Tool/panel')
PYTHON = os.environ.get('DUMMY_VM_PYTHON', '/home/hugokkl/miniconda3/bin/python3')

REBUILT_COORDS = {
    '1': {'displayOffset': 0.0},
    '2': {'displayOffset': 0.0},
    '3': {'displayOffset': 0.0},
    '4': {'displayOffset': 0.0},
    '5': {'displayOffset': 0.0},
    '6': {'displayOffset': 0.0},
}


def run(client, command, timeout=25):
    stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    return stdout.channel.recv_exit_status(), out, err


def ensureRemoteDir(sftp, path):
    current = ''
    for part in path.strip('/').split('/'):
        current += '/' + part
        try:
            sftp.stat(current)
        except IOError:
            sftp.mkdir(current)


def remoteSizeOf(sftp, path):
    try:
        return sftp.stat(path).st_size
    except IOError:
        return -1


def uploadTree(sftp, localRoot, remoteRoot, suffixes):
    ensureRemoteDir(sftp, remoteRoot)
    uploaded = 0
    skipped = 0
    sentBytes = 0
    for dirPath, _, fileNames in os.walk(localRoot):
        for fileName in sorted(fileNames):
            if not fileName.lower().endswith(suffixes):
                continue
            localPath = os.path.join(dirPath, fileName)
            relPath = os.path.relpath(localPath, localRoot).replace(os.sep, '/')
            remotePath = remoteRoot + '/' + relPath
            ensureRemoteDir(sftp, os.path.dirname(remotePath))
            size = os.path.getsize(localPath)
            if remoteSizeOf(sftp, remotePath) == size:
                skipped += 1
                continue
            with open(localPath, 'rb') as handle:
                payload = handle.read()
            with sftp.open(remotePath, 'wb') as handle:
                handle.write(payload)
            uploaded += 1
            sentBytes += size
    return uploaded, skipped, sentBytes


def main():
    if not PASSWORD:
        sys.exit('DUMMY_VM_PASSWORD 未设置：写进 panel_vm.env 或导出环境变量')
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username=USER, password=PASSWORD, timeout=15)

    sftp = client.open_sftp()
    for name in ('server.py', 'index.html', 'three.min.js', 'panel_model.bin'):
        with open(os.path.join(LOCAL, name), 'rb') as handle:
            payload = handle.read()
        with sftp.open(REMOTE_DIR + '/' + name, 'wb') as handle:
            handle.write(payload)
        print('uploaded %s (%d bytes)' % (name, len(payload)))
    uploaded, skipped, sentBytes = uploadTree(sftp, os.path.join(LOCAL, 'urdf'),
                                              REMOTE_DIR + '/urdf', ('.urdf', '.stl'))
    print('uploaded urdf tree: %d file(s), %.1f MB (%d unchanged skipped)'
          % (uploaded, sentBytes / 1048576.0, skipped))
    sftp.close()

    run(client, 'pkill -f "panel/server.py" || true')
    run(client, 'ss -ltnp 2>/dev/null | grep ":8770" | grep -o "pid=[0-9]*" | cut -d= -f2 | sort -u '
                '| while read p; do kill $p; done')
    time.sleep(1.2)

    if '--coords' in sys.argv:
        coordsChannel = client.open_sftp()
        with coordsChannel.open(REMOTE_DIR + '/panel_joints.json', 'wb') as handle:
            handle.write(json.dumps(REBUILT_COORDS, indent=2).encode('utf-8'))
        coordsChannel.close()
        print('rewrote panel_joints.json')

    launch = ('cd "%s" && (setsid nohup %s server.py > panel.log 2>&1 < /dev/null &) ; sleep 0.3 ; echo launched'
              % (REMOTE_DIR, PYTHON))
    code, out, err = run(client, launch, timeout=12)
    print('launch:', out.strip(), err.strip())

    time.sleep(3.0)
    code, out, err = run(client, 'cat "%s/panel.log"' % REMOTE_DIR)
    print('--- panel.log ---')
    print(out.strip() or '(empty)')

    code, out, err = run(client, 'curl -s -m 6 http://127.0.0.1:8770/api/state')
    try:
        data = json.loads(out)
        print('--- state ---')
        print('status=%s serial=%s' % (data['status'], data['serial']))
        for j in data['joints']:
            print('  J%d displayDeg=%s firmwareDeg=%.2f lo=%.1f hi=%.1f displayOffset=%.2f overDeg=%.2f enabled=%s'
                  % (j['n'], '--' if j['displayDeg'] is None else '%.2f' % j['displayDeg'],
                     j['firmwareDeg'], j['lo'], j['hi'], j['displayOffset'], j['overDeg'], j['enabled']))
    except Exception as exc:
        print('state parse failed: %s' % exc)
        print(out[:400])

    client.close()


if __name__ == '__main__':
    main()

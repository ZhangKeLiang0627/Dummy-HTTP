import socket
import sys
import threading

kListenHost = '127.0.0.1'
kListenPort = 8771
kTargetHost = '192.168.28.130'
kTargetPort = 8770


def pump(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def handle(client):
    try:
        upstream = socket.create_connection((kTargetHost, kTargetPort), timeout=10)
    except OSError as exc:
        print('upstream failed: %s' % exc, flush=True)
        client.close()
        return
    upstream.settimeout(None)
    client.settimeout(None)
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    threading.Thread(target=pump, args=(upstream, client), daemon=True).start()


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((kListenHost, kListenPort))
    except OSError as exc:
        print('bind %s:%d failed: %s' % (kListenHost, kListenPort, exc), flush=True)
        sys.exit(1)
    server.listen(64)
    print('relay %s:%d -> %s:%d' % (kListenHost, kListenPort, kTargetHost, kTargetPort), flush=True)
    while True:
        client, _ = server.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == '__main__':
    main()

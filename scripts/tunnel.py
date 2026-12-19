import os
import select
import socket
import threading

import paramiko

HOST = os.environ.get("VM_HOST", "192.168.146.131")
USER = os.environ.get("VM_USER", "root")
PASS = os.environ["VM_PASS"]
LOCAL_PORT = int(os.environ.get("LOCAL_PORT", "18000"))
REMOTE = ("127.0.0.1", 8000)

transport = paramiko.Transport((HOST, 22))
transport.connect(username=USER, password=PASS)

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(("127.0.0.1", LOCAL_PORT))
server.listen(16)
print(f"tunnel listening on 127.0.0.1:{LOCAL_PORT} -> {HOST}:{REMOTE[1]}", flush=True)


def pump(client):
    chan = transport.open_channel("direct-tcpip", REMOTE, client.getpeername())
    try:
        while True:
            r, _, _ = select.select([client, chan], [], [])
            if client in r:
                data = client.recv(4096)
                if not data:
                    break
                chan.sendall(data)
            if chan in r:
                data = chan.recv(4096)
                if not data:
                    break
                client.sendall(data)
    except Exception:
        pass
    finally:
        try:
            chan.close()
        except Exception:
            pass
        client.close()


while True:
    conn, _ = server.accept()
    threading.Thread(target=pump, args=(conn,), daemon=True).start()

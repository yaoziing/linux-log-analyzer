import os
import sys

import paramiko

HOST = os.environ.get("VM_HOST", "192.168.146.131")
USER = os.environ.get("VM_USER", "root")
PASS = os.environ["VM_PASS"]

local, remote = sys.argv[1], sys.argv[2]
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASS, timeout=20, look_for_keys=False, allow_agent=False)
sftp = client.open_sftp()


def ensure_dir(path):
    cur = ""
    for part in path.strip("/").split("/"):
        cur += "/" + part
        try:
            sftp.stat(cur)
        except IOError:
            sftp.mkdir(cur)


for root, dirs, files in os.walk(local):
    dirs[:] = [d for d in dirs if d not in (".venv", "__pycache__", ".git", "node_modules")]
    rel = os.path.relpath(root, local).replace("\\", "/")
    rdir = remote if rel == "." else f"{remote}/{rel}"
    ensure_dir(rdir)
    for name in files:
        sftp.put(os.path.join(root, name), f"{rdir}/{name}")
        print("uploaded", f"{rdir}/{name}")

sftp.close()
client.close()

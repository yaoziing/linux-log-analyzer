import os
import sys
import paramiko

HOST = os.environ.get("VM_HOST", "192.168.146.131")
USER = os.environ.get("VM_USER", "root")
PASS = os.environ["VM_PASS"]

if len(sys.argv) > 1:
    cmd = " ".join(sys.argv[1:])
else:
    cmd = sys.stdin.read()

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(
    HOST,
    username=USER,
    password=PASS,
    timeout=20,
    look_for_keys=False,
    allow_agent=False,
)

stdin, stdout, stderr = client.exec_command(cmd, timeout=int(os.environ.get("VM_TIMEOUT", "300")))
out = stdout.read().decode("utf-8", errors="replace")
err = stderr.read().decode("utf-8", errors="replace")
code = stdout.channel.recv_exit_status()
sys.stdout.write(out)
if err:
    sys.stderr.write(err)
client.close()
sys.exit(code)

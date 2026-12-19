#!/usr/bin/env bash
# 故障演练脚本：nginx502 | diskfull | cleanup | status
set -uo pipefail

NGINX_CONF=/etc/nginx/fault-demo.conf
LOOP_IMG=/var/tmp/fault-disk.img
MNT=/mnt/fault-disk

case "${1:-status}" in
  nginx502)
    cat > "$NGINX_CONF" <<'CONF'
server {
    listen 8088;
    server_name _;
    access_log /var/log/nginx/fault-access.log;
    location / {
        proxy_pass http://127.0.0.1:9999;
        proxy_connect_timeout 2s;
        proxy_read_timeout 2s;
    }
}
CONF
    nginx -t >/dev/null 2>&1 && systemctl reload nginx
    for i in 1 2 3 4 5; do
      curl -s -o /dev/null -w "request $i -> HTTP %{http_code}\n" http://127.0.0.1:8088/ || true
    done
    ;;
  diskfull)
    mkdir -p "$MNT"
    dd if=/dev/zero of="$LOOP_IMG" bs=1M count=120 status=none
    mkfs.ext4 -q -F "$LOOP_IMG"
    mount -o loop "$LOOP_IMG" "$MNT"
    dd if=/dev/zero of="$MNT/fill.bin" bs=1M status=none 2>/dev/null || true
    df -hP "$MNT"
    ;;
  cleanup)
    umount "$MNT" 2>/dev/null || true
    rm -f "$LOOP_IMG"
    : > "$NGINX_CONF"
    nginx -t >/dev/null 2>&1 && systemctl reload nginx
    echo "cleanup done"
    ;;
  status)
    df -hP -x tmpfs -x devtmpfs
    echo "---"
    ls -la /var/log/log-analyzer/archive/ 2>/dev/null | tail -5
    ;;
  *)
    echo "usage: $0 {nginx502|diskfull|cleanup|status}"
    exit 1
    ;;
esac

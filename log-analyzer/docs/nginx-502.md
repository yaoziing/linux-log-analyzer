# Nginx 502 Bad Gateway 排查手册

## 现象
- 浏览器或 curl 返回 `502 Bad Gateway`
- 用户反馈接口全部不可用，但 Nginx 进程仍在

## 可能原因
1. 后端 upstream 未监听：端口写错、后端进程未启动或已崩溃（最常见）
2. 后端响应超时：`upstream timed out`，接口慢或 `proxy_read_timeout` 过短
3. 后端返回非法响应：`upstream sent invalid header` / `upstream prematurely closed connection`
4. 连接数打满：`worker_connections are not enough`

## 验证步骤
1. `service_status("nginx")` 确认 Nginx 本身是否存活
2. `tail_error("nginx", 30)` 或 `search_archive(service="nginx", keyword="connect() failed")` 查看错误日志
3. `query_journal("nginx", "-30min", "err")` 查看 systemd 侧错误
4. 如需确认后端端口：`service_status("mysqld")` 或结合业务方确认 upstream 地址

## 判断标准
- 日志含 `connect() failed (111: Connection refused) while connecting to upstream`：后端未监听，检查 upstream 端口和后端进程
- 日志含 `upstream timed out (110: Connection timed out)`：后端处理慢，查后端慢查询、线程池或调大超时
- 日志含 `no live upstreams`：所有后端都被健康检查摘除
- 日志含 `worker_connections are not enough`：连接数上限不足

## 处理
1. 后端未监听：启动后端进程，或修正 Nginx `proxy_pass` 端口后 `nginx -t && systemctl reload nginx`
2. 超时：定位后端慢请求（慢查询日志 / 线程堆栈），临时调大 `proxy_read_timeout`
3. 恢复后用 `curl -I` 复测，确认 502 消失，并观察 `tail_error("nginx")` 5 分钟无新增

## 关联指纹
`connect() failed (111: Connection refused) while connecting to upstream`

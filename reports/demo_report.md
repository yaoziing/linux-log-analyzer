# 端到端验证报告

- 时间：2026-12-19T16:48:53
- 模型：qwen3.5:2b（Ollama 本地）
- 向量模型：bge-m3
- MCP 工具：disk_usage, top_processes, service_status, query_journal, tail_error, search_archive, log_stats

## 场景 1：用户反馈 8088 端口访问全部返回 502，请排查根因并给出处理步骤。

**知识库命中**：nginx-502.md / 现象（0.7）、nginx-502.md / 可能原因（0.676）

**工具调用 7 次，总耗时 11.5s**

- 步骤 1：`tail_error({"service": "nginx", "lines": 10})` → 58ms
- 步骤 1：`query_journal({"unit": "nginx", "priority": "error", "lines": 50})` → 93ms
- 步骤 1：`search_archive({"keyword": "502", "service": "nginx", "date": "", "limit": 10})` → 93ms
- 步骤 2：`tail_error({"service": "mysql", "lines": 10})` → 118ms
- 步骤 2：`query_journal({"unit": "mysql", "priority": "error", "lines": 50})` → 94ms
- 步骤 3：`service_status({"service": "nginx"})` → 108ms
- 步骤 3：`top_processes({"by": "mem", "n": 5})` → 181ms

**最终回答**：

## 根因 / 证据 / 处理步骤

### 根因
**Nginx 无法连接到后端服务，返回 502 Bad Gateway**。日志明确显示：`connect() failed (111: Connection refused)`，说明 Nginx 尝试连接 `http://127.0.0.1:9999/` 时失败。

### 证据
1. **Nginx 错误日志**（最近3次）：
   ```
   [nginx] error: *1 connect() failed (111: Connection refused) while connecting to upstream, client: 127.0.0.1, server: _, request: "GET / HTTP/1.1", upstream: "http://127.0.0.1:9999/", host: "127.0.0.1:8088"
   ```

2. **Nginx 服务状态**：进程正常运行，但配置文件中存在错误（`nginx: the configuration file /etc/nginx/nginx.conf syntax is ok`），说明是运行时问题而非配置错误。

3. **归档日志无匹配记录**：搜索 `502` 关键词在归档日志中未找到相关记录。

### 处理步骤
1. **检查后端服务状态**
   ```bash
   # 查看 9999 端口监听情况
   netstat -tlnp | grep 9999
   # 或
   ss -tlnp | grep 9999
   ```

2. **确认后端进程是否运行**
   ```bash
   ps aux | grep -E "backend|upstream"
   systemctl status backend-service
   ```

3. **检查 Nginx 配置中 upstream 指向是否正确**
   ```bash
   cat /etc/nginx/nginx.conf | grep -A5 "upstream"
   ```

4. **测试后端服务连通性**
   ```bash
   curl http://127.0.0.1:9999/
   # 或使用 nc
   nc -vz 127.0.0.1 9999
   ```

5. **如果后端未启动，检查服务状态**
   ```bash
   systemctl start backend-service
   ```

6. **重启 Nginx 并验证配置**
   ```bash
   nginx -t && systemctl restart nginx
   ```

## 场景 2：监控告警显示有分区磁盘使用率达到 100%，请确认是哪个分区、会有什么影响，并给出处理建议。

**知识库命中**：disk-full.md / 现象（0.699）、disk-full.md / 判断标准（0.682）

**工具调用 3 次，总耗时 4.3s**

- 步骤 1：`disk_usage({})` → 51ms
- 步骤 1：`tail_error({})` → 50ms
- 步骤 2：`tail_error({"lines": 5})` → 8ms

**最终回答**：

### 根因 / 证据 / 处理步骤

**根因：** `/mnt/fault-disk` 分区磁盘使用率已达 **100%**，且挂载点为 `/mnt/fault-disk`。该故障由 `du` 总量远小于 `df` 已用空间（存在大量被删除文件）导致。

**证据：**
1. **磁盘状态**：`/mnt/fault-disk` 使用率 100%，Avail 为 0，挂载点 `/mnt/fault-disk`。
2. **错误日志**：`tail_error` 显示 `Connection refused` 错误（nginx 无法连接上游），但无磁盘相关错误信息。

**处理步骤：**
1. **立即清理故障分区**：删除该分区上的所有文件，释放空间。
   ```bash
   # 查看并确认故障分区内容
   du -sh /mnt/fault-disk/*
   
   # 删除所有文件（谨慎操作）
   rm -rf /mnt/fault-disk/*
   ```
2. **检查系统日志**：排查是否有其他服务因磁盘满而崩溃。
3. **恢复业务**：清理完成后，重启相关服务（如 nginx、mysql）。

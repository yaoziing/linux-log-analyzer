# 磁盘空间不足排查手册

## 现象
- `df -h` 显示分区使用率 100% 或接近 100%
- 服务写入失败：Nginx 报 `No space left on device`，MySQL 报 `Disk is full` 或无法写入 binlog/临时表
- 系统日志出现 `No space left on device`

## 可能原因
1. 日志文件未轮转，单个日志文件过大（`/var/log` 下 nginx、messages、mysql 日志）
2. 临时文件堆积：`/tmp`、`/var/tmp`、应用上传目录
3. 已删除但被进程占用的文件未释放空间（`lsof | grep deleted`）
4. 数据库 binlog、慢查询日志、备份文件未清理
5. 核心转储文件 `core.*` 占用

## 验证步骤
1. `disk_usage()` 查看哪个分区满、使用率多少
2. `top_processes("cpu")` 查看是否有异常写入进程（可选）
3. `tail_error("", 30)` 查看是否有 `No space left on device` 相关事件
4. `search_archive(keyword="No space left")` 确认受影响服务
5. 登录主机后用 `du -sh /var/* | sort -h`、`find / -xdev -size +500M` 定位大文件

## 判断标准
- `df` 中目标分区 `Use%` ≥ 95%，且 `Avail` 小于 1G → 磁盘告急
- 错误日志出现 `No space left on device` → 已实际影响写入
- `du` 总量远小于 `df` 已用 → 存在 deleted 文件占用

## 处理
1. 优先清理可再生的旧日志与临时文件，**不要直接删除正在写入的日志文件**，用 `truncate -s 0 <file>` 或 `logrotate -f`
2. deleted 文件占用：重启持有该文件句柄的进程释放空间
3. binlog：确认主从同步位点后 `PURGE BINARY LOGS BEFORE ...`
4. 恢复后复查 `disk_usage()`，使用率降到 80% 以下再收尾
5. 长期：配置 logrotate 保留 7 天、监控分区 85% 告警

## 关联指纹
`No space left on device`、`Disk is full`

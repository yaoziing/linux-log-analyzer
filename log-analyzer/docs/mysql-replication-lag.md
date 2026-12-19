# MySQL 主从延迟排查手册

## 现象
- 监控显示 `Seconds_Behind_Master` / `Seconds_Behind_Source` 持续增大
- 写入主库后，从库读到旧数据
- 从库应用线程报错，复制中断

## 可能原因
1. 主库有大事务或批量写入（DDL、大 DELETE、全表 UPDATE），从库回放慢
2. 从库单线程回放，主库并发高
3. 从库硬件/IO 不足，或存在慢查询、备份任务抢占资源
4. 从库磁盘满导致 relay log 无法写入
5. 主从参数不一致（如 `sync_binlog`、`innodb_flush_log_at_trx_commit`）

## 验证步骤
1. `service_status("mysqld")` 确认从库实例存活
2. `tail_error("mysql", 30)` 查看是否有复制报错（`Slave_SQL_Running: No`、`Relay log read failure`）
3. `search_archive(service="mysql", keyword="replication")`
4. 登录 MySQL 执行 `SHOW REPLICA STATUS\G`，关注 `Seconds_Behind_Source`、`Last_SQL_Error`、`Relay_Log_Space`
5. `disk_usage()` 排除从库磁盘满

## 判断标准
- `Seconds_Behind_Source` 持续增长且 `Slave_IO_Running=Yes`、`Slave_SQL_Running=Yes` → 回放慢，多为大事务或单线程瓶颈
- `Slave_SQL_Running=No` 且有 `Last_SQL_Error` → 复制中断，需要按错误修复后重启复制
- error log 含 `Disk is full` 或 `Relay log` 错误 → 先解决磁盘问题

## 处理
1. 大事务：拆分批量写入，避免一次性大 DELETE/UPDATE
2. 回放慢：开启并行复制（`replica_parallel_workers`、`replica_parallel_type=LOGICAL_CLOCK`）
3. 复制中断：定位冲突数据，按 GTID 跳过或修复后 `START REPLICA`
4. 资源不足：错峰执行备份，降低从库读压力
5. 恢复后确认延迟回落到秒级，并复测从库读取到最新数据

## 关联指纹
`Slave_SQL_Running: No`、`Seconds_Behind_Master`、`replication`、`Relay log`

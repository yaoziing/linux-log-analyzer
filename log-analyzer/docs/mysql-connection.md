# MySQL 连接失败与连接数打满排查手册

## 现象
- 应用报 `Can't connect to MySQL server` / `Too many connections`
- `mysql -uroot` 连接被拒绝或超时
- 业务接口大量 500，数据库相关日志激增

## 可能原因
1. 实例未运行或启动失败（端口 3306 未监听）
2. 连接数达到 `max_connections` 上限：`Too many connections`
3. 连接风暴：应用连接池配置过大、连接泄漏、慢查询占满连接
4. 认证失败：密码错误、用户 host 限制（`Access denied for user`）
5. 磁盘满或内存不足导致 mysqld 被 OOM Kill

## 验证步骤
1. `service_status("mysqld")` 确认实例状态（active / failed）
2. `query_journal("mysqld", "-30min", "err")` 查看启动失败或崩溃原因
3. `tail_error("mysql", 30)` 查看 MySQL error log 归档
4. `search_archive(service="mysql", keyword="Too many connections")`
5. `top_processes("mem")` 确认内存是否被 mysqld 占满或存在 OOM

## 判断标准
- error log 含 `Too many connections` → 连接数打满，需要清理空闲连接并调整上限
- error log 含 `Access denied for user` → 认证/权限问题，核对账号密码与 host
- `systemctl status mysqld` 为 failed 且日志含 `Cannot allocate memory` → 内存不足
- 日志含 `InnoDB: Unable to lock ./ibdata1` → 已有实例占用数据目录

## 处理
1. 实例未运行：`systemctl start mysqld`，启动失败先看 error log 首条报错
2. 连接数满：`SHOW PROCESSLIST` 找出 Sleep 很久的连接；临时 `SET GLOBAL max_connections=500`，长期优化连接池与慢查询
3. 认证失败：核对账号、密码、`user@host` 授权
4. 内存不足：降低 `innodb_buffer_pool_size` 或扩容
5. 恢复后复测连接，并观察 `tail_error("mysql")` 不再新增

## 关联指纹
`Too many connections`、`Access denied for user`、`Can't connect to local MySQL server`

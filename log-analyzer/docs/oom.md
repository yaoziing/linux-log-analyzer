# 内存不足与 OOM 排查手册

## 现象
- 服务进程突然消失、被 systemd 重启
- 日志出现 `Out of memory`、`Killed process`、`oom-kill`
- 系统响应变慢，SSH 登录卡顿

## 可能原因
1. 进程内存泄漏，RSS 持续增长
2. 单个大内存进程（MySQL buffer pool、Java 堆、缓存服务）挤占全部内存
3. 无 swap 或 swap 过小，内核直接触发 OOM Killer
4. 日志/临时文件写入内存盘（tmpfs）占满内存

## 验证步骤
1. `top_processes("mem")` 查看 RSS 最高的进程
2. `query_journal("", "-1h", "err")` 查找 `Out of memory` / `Killed process`
3. `tail_error("", 30)` 查看归档中的 OOM 相关事件
4. `search_archive(keyword="Out of memory")` 确认被杀的进程名
5. 必要时 `free -h` 查看可用内存与 swap

## 判断标准
- 日志含 `Killed process <pid> (<name>) total-vm:... anon-rss:...` → 该进程被 OOM Killer 杀死
- 某进程 RSS 占物理内存 70% 以上且持续增长 → 内存泄漏或配置过大
- `free` 显示 available 长期低于 10% → 需要扩容或限制内存

## 处理
1. 确认被杀进程后评估是否自动拉起，必要时调整 `systemd` 的 `MemoryMax`
2. 内存泄漏：保留现场（heap dump / core），滚动重启并排查代码
3. 数据库：调低 `innodb_buffer_pool_size` 到物理内存 50%-60%
4. 长期：增加监控告警（可用内存 < 10%），配置合理的 swap

## 关联指纹
`Out of memory`、`Killed process`、`oom-kill`

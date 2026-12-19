# 日志字段与 MCP 工具说明

## 归档字段（JSONL）
每条事件一行 JSON，字段含义：

| 字段 | 说明 |
|---|---|
| ts | 事件时间，ISO8601，东八区 |
| host | 主机名 |
| service | 服务名：nginx / mysql / systemd 单元名 |
| level | 级别：critical / error / warning / info |
| msg | 原始消息（截断到 500 字符） |
| fingerprint | 归一化后的消息模板：时间→`<TS>`、IP→`<IP>`、数字→`<N>`、长十六进制→`<HEX>` |
| fingerprint_id | `md5(service + fingerprint)` 前 12 位，用于聚合去重 |
| source | 来源：`file:/var/log/nginx/error.log` 或 `journald` |

## MCP 工具清单（全部只读）
| 工具 | 用途 | 对应命令 |
|---|---|---|
| `disk_usage()` | 查看分区使用率 | `df -hP` |
| `top_processes(by, n)` | 查看 CPU/内存占用最高的进程 | `ps --sort=-%cpu` |
| `service_status(service)` | 查看 systemd 服务状态 | `systemctl status` |
| `query_journal(unit, since, priority, lines)` | 查询 systemd 日志 | `journalctl -u ... -p err` |
| `tail_error(service, lines)` | 查看归档中最新的错误事件 | 读 JSONL 归档 |
| `search_archive(keyword, service, date, limit)` | 按关键字检索并按指纹聚合 | 读 JSONL 归档 |
| `log_stats(date)` | 按服务/级别统计事件数量 | 读 JSONL 归档 |

## 排查顺序建议
1. `log_stats()` 看整体有没有异常高峰
2. `tail_error()` 或 `search_archive()` 定位错误指纹
3. `disk_usage()` / `service_status()` / `top_processes()` 验证根因
4. 对照 runbook 给出处理步骤
5. 恢复后再次调用工具确认错误不再新增

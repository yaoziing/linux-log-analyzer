# 基于 Linux 的智能日志分析与故障排查助手

本地大模型（Ollama）+ 知识库（RAG）+ MCP 只读工具编排的运维排障实验项目。

## 架构

```
Nginx / MySQL / systemd 日志
        │  rsyslog imfile 汇聚
        ▼
/var/log/log-analyzer/raw/app-errors.log
        │  cron 每 5 分钟运行 collect.py（增量 offset + 指纹归一化）
        ▼
/var/log/log-analyzer/archive/YYYY-MM-DD.jsonl
        │
        ├── MCP Server（127.0.0.1:8000/mcp，7 个只读工具，审计日志）
        │        ▲ SSH 隧道 127.0.0.1:18000
        │   Cherry Studio（Windows）
        └── 知识库 runbook（bge-m3 向量检索）→ qwen3.5:2b 推理 → 根因 + 证据 + 处理步骤
```

## 运行环境

| 组件 | 位置 | 版本/说明 |
|---|---|---|
| Rocky Linux | 虚拟机 192.168.146.131 | 9.4，2C / 5G，SELinux Disabled |
| Nginx | 虚拟机 | 1.20.1，系统服务运行中 |
| MySQL | 虚拟机 | 8.0.46，日志 `/var/log/mysql/mysqld.log` |
| Python | 虚拟机 | 3.11.13（venv: `/opt/log-analyzer/.venv`），mcp 2.4.0 |
| Ollama | Windows 宿主机 | 0.40.14，`127.0.0.1:11434` |
| 对话模型 | 宿主机 | `qwen3.5:2b`（1.9B，支持 tools） |
| 向量模型 | 宿主机 | `bge-m3`（1024 维） |
| Cherry Studio | Windows 宿主机 | 通过隧道连接 MCP |

## 目录结构（虚拟机 /opt/log-analyzer）

```
collect.py              日志采集与结构化归档
mcp_server.py           MCP Server（streamable-http，127.0.0.1:8000/mcp）
fault_inject.sh         故障演练脚本（nginx502 / diskfull / cleanup / status）
docs/                   知识库文档（6 篇 runbook + cherry-studio-setup.md 接入排障指南）
deploy/                 rsyslog / cron / systemd 配置
audit/audit.jsonl       工具调用审计
state/offsets.json      采集 offset 状态
```

## 已完成的部署

1. `dnf install python3.11 python3.11-pip mysql-server`，启动 mysqld
2. venv 安装 `mcp`，部署 `/opt/log-analyzer`
3. `/etc/rsyslog.d/10-log-analyzer.conf`：imfile 汇聚 nginx/mysql error 日志到 `raw/app-errors.log`
4. `/etc/cron.d/log-analyzer`：每 5 分钟采集一次
5. `/etc/systemd/system/log-analyzer-mcp.service`：MCP 服务常驻
6. Nginx 增加独立 include `/etc/nginx/fault-demo.conf`（8088 故障演练站点，默认空文件）

## MCP 工具（全部只读）

| 工具 | 说明 |
|---|---|
| `disk_usage()` | 本机分区使用率（过滤 overlay/nfs） |
| `top_processes(by, n)` | CPU/内存 Top 进程 |
| `service_status(service)` | systemd 服务状态 |
| `query_journal(unit, since, priority, lines)` | journalctl 查询 |
| `tail_error(service, lines)` | 归档中最新错误 |
| `search_archive(keyword, service, date, limit)` | 关键字检索 + 指纹聚合 |
| `log_stats(date)` | 服务/级别统计 |

安全：固定 argv、`shell=False`、参数白名单、10s 超时、输出 8KB 截断、每次调用写审计。

## 实测验证结果（2026-12-19）

故障注入：`fault_inject.sh nginx502`（8088 反代到未监听端口）+ `fault_inject.sh diskfull`（100MB loop 分区写满）。

| 场景 | 知识库命中 | 工具调用 | 模型定位耗时 | 结论 |
|---|---|---|---|---|
| 8088 端口 502 | nginx-502.md（0.700） | 7 次 | 11.5s | 定位 upstream 127.0.0.1:9999 Connection refused |
| 分区 100% | disk-full.md（0.699） | 3 次 | 4.3s | 定位 `/mnt/fault-disk`（/dev/loop0）100% |

- 归档事件：11 条（nginx error 7、mysql warning 2、sshd 1、rsyslog 1）；17:04 复测后累计 16 条，`search_archive` 把 12 条 `connect() failed` 聚合为 1 类，`disk_usage` 返回 `/dev/loop0 100% /mnt/fault-disk`
- 审计记录：10 条工具调用
- 报告：`reports/demo_report.md`、`reports/demo_report.json`
- 验证脚本：`scripts/agent_demo.py`（Ollama + bge-m3 + MCP 端到端）

## Cherry Studio 接入步骤

1. 启动隧道（保持窗口开启）：双击 `start_tunnel.bat`，或手动执行
   `ssh -N -L 18000:127.0.0.1:8000 root@192.168.146.131`
2. 设置 → 模型服务 → Ollama：地址 `http://127.0.0.1:11434`，确认模型列表有 `qwen3.5:2b` 与 `bge-m3`
3. 设置 → MCP 服务器 → 添加：
   - 名称：`log-analyzer`
   - 类型：可流式传输的 HTTP（streamableHttp）
   - URL：`http://127.0.0.1:18000/mcp`
   - 保存后应显示 7 个工具
4. 知识库 → 新建 → 嵌入模型选 `bge-m3` → 上传 `log-analyzer/docs/` 下 6 个 md 文件
5. 助手 → 新建：模型 `qwen3.5:2b`，开启 MCP `log-analyzer`，关联知识库，系统提示词粘贴 `log-analyzer/system_prompt.txt`
6. 提问：`8088 端口访问全部返回 502，请排查根因并给出处理步骤`

> 排障要点（小模型常见问题）：关闭“深度思考”；设置 → 内置工具 中关闭浏览器/代码执行/网页搜索；助手设置里确认 `log-analyzer` 已勾选且 `mcpMode=auto`；只凭知识库作答或幻觉工具名时，换用硅基流动 `Qwen/Qwen2.5-7B-Instruct` 或使用强化版提示词。完整说明见 [docs/cherry-studio-setup.md](docs/cherry-studio-setup.md)。

## 自检

```bash
cd scripts && python healthcheck.py
```

检查 Ollama、`qwen3.5:2b`、`bge-m3`、向量维度、隧道、MCP 7 个工具、工具实际调用、runbook 数量与验证报告，全部通过输出 `11/11 checks passed`。

## 故障演练

```bash
/opt/log-analyzer/fault_inject.sh nginx502   # 8088 反代到 127.0.0.1:9999，触发 502 错误日志
/opt/log-analyzer/fault_inject.sh diskfull   # 挂载 100MB loop 分区并写满
/opt/log-analyzer/fault_inject.sh cleanup    # 清理故障，恢复原状
/opt/log-analyzer/fault_inject.sh status
/opt/log-analyzer/.venv/bin/python /opt/log-analyzer/collect.py   # 手动采集（cron 每 5 分钟自动）
```

## 简历表述参考

- 负责日志采集链路：rsyslog imfile 汇聚 Nginx/MySQL 错误日志，Python 脚本基于 inode+offset 增量解析，归一化指纹聚合，JSONL 按天归档，cron 定时执行与 7 天保留
- 负责知识库与模型接入：Ollama 本地部署 qwen3.5:2b 与 bge-m3，Cherry Studio 构建 6 篇 runbook 知识库，按小节切块 + 向量检索注入上下文
- 负责 MCP 工具编排：基于 mcp 2.x 实现 7 个只读工具，参数白名单 + shell=False + 超时/截断 + 审计日志，SSH 隧道接入 Cherry Studio
- 效果：故障注入演练中，502 与磁盘满两类故障由模型自主调用工具定位，耗时 4–12 秒，输出根因、证据与处理步骤

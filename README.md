# 智能日志分析与故障排查助手（Ollama + RAG + MCP）

基于 Linux 的智能日志分析与故障排查助手：rsyslog 汇聚日志、Python 增量采集与指纹聚合、Ollama 本地模型 + bge-m3 知识库检索、MCP 只读工具编排，实现"采集 → 分析 → 工具验证"的排障闭环。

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
        ├── MCP Server（127.0.0.1:8000/mcp，7 个只读工具 + 审计）
        │        ▲ SSH 隧道 127.0.0.1:18000
        │   Cherry Studio（Windows）
        └── 知识库 runbook（bge-m3 向量检索）→ qwen3.5:2b 推理 → 根因 + 证据 + 处理步骤
```

## 仓库结构

```
log-analyzer/            部署到 Linux 虚拟机的项目本体
  collect.py             日志采集与 JSONL 归档（inode+offset 增量、指纹聚合）
  mcp_server.py          MCP Server（mcp 2.x，streamable-http，7 个只读工具）
  fault_inject.sh        故障演练脚本（nginx502 / diskfull / cleanup）
  docs/                  知识库文档（6 篇排障手册 + Cherry Studio 接入排障指南）
  deploy/                rsyslog / cron / systemd 配置
  system_prompt.txt      Cherry Studio 助手系统提示词
  README.md              部署与验证详细说明
scripts/                 本机验证与运维辅助脚本
  agent_demo.py          端到端验证：Ollama + bge-m3 + MCP
  healthcheck.py         一键自检：模型、向量、隧道、MCP 工具、文档、报告
  mcp_client.py          轻量 MCP HTTP 客户端（无第三方依赖）
  tunnel.py              SSH 端口转发（127.0.0.1:18000 → VM:8000）
  upload.py              项目文件上传（SFTP）
  vm_ssh.py              远程命令执行
reports/                 验证报告与 Cherry Studio 联调记录
start_tunnel.bat         Windows 一键建立 SSH 隧道
```

## 实测结果（2026-12-19）

| 场景 | 知识库命中 | MCP 工具调用 | 模型定位耗时 | 结论 |
|---|---|---|---|---|
| 8088 端口 502 | nginx-502.md（0.700） | 7 次 | 11.5s | 定位 upstream `127.0.0.1:9999` Connection refused |
| 分区使用率 100% | disk-full.md（0.699） | 3 次 | 4.3s | 定位 `/mnt/fault-disk`（/dev/loop0）100% |

完整报告见 [reports/demo_report.md](reports/demo_report.md)。

补充复测（17:04 重新注入故障）：归档累计 16 条事件，`search_archive` 将 12 条 `connect() failed` 聚合为 1 类；`disk_usage` 准确返回 `/dev/loop0 107M 105M 0 100% /mnt/fault-disk`。

### Cherry Studio 联调结论

- MCP 添加成功（streamableHttp，详情页“已连接”、工具 7 个），知识库 `log-analyzer-runbooks` 就绪
- 助手绑定 MCP + 自动模式 + 关联知识库后，`qwen3.5:2b` 仍倾向只调用知识库工具 `kb_list` / `kb_read`，审计日志无 `tools/call` 到达；开启深度思考时会幻觉不存在的工具名
- 处理建议：关闭“深度思考”、使用强化版提示词强制先调用 `tail_error` / `search_archive`，或切换硅基流动 `Qwen/Qwen2.5-7B-Instruct`
- 详细过程与验收标准见 [reports/cherry-studio-run-2026-12-19.md](reports/cherry-studio-run-2026-12-19.md)，配置与排障见 [log-analyzer/docs/cherry-studio-setup.md](log-analyzer/docs/cherry-studio-setup.md)

## 快速开始

1. Linux 虚拟机（Rocky 9 / Ubuntu 22.04，2C/4G 以上）：安装 `python3.11`、`nginx`、`mysql-server`、`rsyslog`
2. 将 `log-analyzer/` 上传到 `/opt/log-analyzer`，创建 venv 并 `pip install mcp`
3. 按 `log-analyzer/deploy/` 安装 rsyslog、cron、systemd 配置并启动 `log-analyzer-mcp`
4. Windows 宿主机：Ollama 拉取 `qwen3.5:2b` 与 `bge-m3`，运行 `start_tunnel.bat` 建立隧道
5. Cherry Studio：添加 MCP（`http://127.0.0.1:18000/mcp`）、用 `log-analyzer/docs/` 建知识库、助手粘贴 `system_prompt.txt`
6. 故障演练：`fault_inject.sh nginx502` / `diskfull`，然后向助手提问
7. 一键自检：`cd scripts && python healthcheck.py`（应输出 11/11 passed）

详细步骤与部署细节见 [log-analyzer/README.md](log-analyzer/README.md)。

## 安全说明

- MCP 工具全部只读：固定 argv、`shell=False`、参数白名单、10s 超时、输出截断、审计日志
- 仓库不包含任何密码、API Key 或内网凭据；脚本通过环境变量读取认证信息

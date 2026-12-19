# Cherry Studio 联调记录（2026-12-19）

记录 Cherry Studio（Windows）+ Ollama `qwen3.5:2b` + 虚拟机 MCP Server 的实际联调过程，用于复盘小模型工具编排的问题。

## 环境

- Cherry Studio 已配置硅基流动与 Ollama，模型列表含 `qwen3.5:2b`、`bge-m3`
- MCP `log-analyzer`：`streamableHttp`，URL `http://127.0.0.1:18000/mcp`（SSH 隧道到虚拟机 8000）
- 虚拟机：Rocky Linux 9.4，`log-analyzer-mcp` active
- 故障注入：8088 端口 502（5 次请求）+ 100MB loop 分区写满
- 归档：`/var/log/log-analyzer/archive/2026-12-19.jsonl` 共 16 条事件

## 时间线

| 时间 | 操作 | 结果 |
|---|---|---|
| 16:58 | 添加 MCP `log-analyzer`（快速创建 → 可流式传输的 HTTP） | 详情页显示“已连接”、工具(7) |
| 17:03 | 新建知识库 `log-analyzer-runbooks`，嵌入模型 `silicon::BAAI/bge-m3`，导入 `docs/` | docs 目录就绪 |
| 17:04 | 重新注入 502 与磁盘满故障并采集 | 归档新增 5 条 nginx error，`/dev/loop0` 100% |
| 17:05 | 助手提问 8088 端口 502（首次） | 模型反复调用“执行浏览器测试”“基本语法测试”等不存在的工具，全部报错 |
| 17:07 | 查数据库：`assistant_mcp_server` 为空、`mcpMode=manual`、`reasoning_effort=low`、知识库未关联 | 定位原因 |
| 17:09 | 关联知识库后再次提问 | 模型给出结构化回答，但证据为编造的 nginx.conf 示例；审计无新增 |
| 17:11 | 助手绑定 `log-analyzer`、`mcpMode=auto`、关联知识库后提问 | 模型调用 `kb_list`、`kb_read`（知识库工具），仍未调用 7 个 MCP 工具 |
| 17:13 | 复查审计日志 | 仍为 11 条，无 `tools/call` 到达 MCP |

## 结论

1. **链路本身正常**：MCP 连接成功、7 个工具可见；`scripts/agent_demo.py` 用同一套工具与知识库跑通了两个场景（502 用 7 次工具调用 11.5s，磁盘满 3 次 4.3s）。
2. **Cherry Studio 侧的问题出在模型工具选择**：`qwen3.5:2b` 在“知识库工具 + MCP 工具”并存时倾向只调用 `kb_list`/`kb_read`；开启深度思考时还会幻觉工具名。
3. **待完成**：关闭“深度思考”、用强化版提示词强制“先调 tail_error / search_archive 取证”，或把助手模型切换为硅基流动 `Qwen/Qwen2.5-7B-Instruct`，然后以 `audit.jsonl` 是否新增 `tail_error` 记录作为验收标准。

## 验收标准

- 审计日志新增 `tail_error` 或 `search_archive` 记录
- 回答引用真实日志：`connect() failed (111: Connection refused)`、`upstream: "http://127.0.0.1:9999/"`、`host: "127.0.0.1:8088"`
- 磁盘问题回答指出 `/mnt/fault-disk`（`/dev/loop0`）100%

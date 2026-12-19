# Cherry Studio 接入与排障指南

适用于 Cherry Studio（Windows 桌面版）+ Ollama 本地模型 + 远程 Linux 上的 MCP Server。

## 1. 前置：SSH 隧道

MCP Server 只监听虚拟机 `127.0.0.1:8000`，Windows 侧通过隧道访问：

```bash
ssh -N -L 18000:127.0.0.1:8000 root@<虚拟机IP>
```

或双击仓库根目录的 `start_tunnel.bat`。窗口保持开启，关闭即断开。

验证隧道：`http://127.0.0.1:18000/mcp` 在 Cherry Studio 中能显示工具即可。

## 2. 添加 MCP 服务器

路径：设置 → MCP → 右上角 `+ 添加`。

- 菜单里选 **快速创建**（新版菜单项为：快速创建 / 从 JSON 导入 / 导入 DXT 包 / 导入 MCPB 包 / 导出为 JSON）
- 类型选 **可流式传输的 HTTP（streamableHttp）**
- 名称：`log-analyzer`
- URL：`http://127.0.0.1:18000/mcp`

保存后进入详情页应显示 **已连接** 与 **工具(7)**。

备用方式：**从 JSON 导入**，粘贴：

```json
{
  "mcpServers": {
    "log-analyzer": {
      "type": "streamableHttp",
      "name": "log-analyzer",
      "description": "Linux 日志分析与故障排查只读工具集",
      "url": "http://127.0.0.1:18000/mcp",
      "isActive": true
    }
  }
}
```

## 3. 创建知识库

左侧 **知识库** → 新建：
- 名称：`log-analyzer-runbooks`
- 嵌入模型：`BAAI/bge-m3`（硅基流动）或 `bge-m3`（Ollama）均可
- 添加 **目录**：`log-analyzer/docs`（6 个 md 文件）

等待状态全部变为“就绪”。Cherry Studio 会把知识库封装成 `kb_list` / `kb_read` 工具提供给模型。

## 4. 创建助手

左侧 **助手** → 新建：
- 名称：`日志排障助手`
- 模型：`qwen3.5:2b`（Ollama）
- **MCP 服务器**：勾选 `log-analyzer`，模式选 **自动**（`mcpMode: auto`）
- **知识库**：关联 `log-analyzer-runbooks`
- **系统提示词**：粘贴 `log-analyzer/system_prompt.txt`

> 只勾选 `log-analyzer`，不要同时启用天气查询、nl2sql 等其他 MCP，避免工具列表过长。

## 5. 验证是否真的调用了 MCP

**以服务端审计日志为准**，不要只看回答文字：

```bash
wc -l /opt/log-analyzer/audit/audit.jsonl
tail -3 /opt/log-analyzer/audit/audit.jsonl
```

正常调用应出现 `tail_error`、`search_archive`、`disk_usage` 等记录。如果行数不变，说明模型没有真正调用 MCP。

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 模型反复调用“执行浏览器测试”“基本语法测试”等不存在的工具，全部报错 | 小模型（2B）在思考模式下幻觉工具名；或内置工具未关闭 | 关闭“深度思考”；设置 → 内置工具 中关闭浏览器/代码执行/网页搜索；只保留 MCP `log-analyzer` |
| 回答只引用知识库，不调 MCP 工具，审计无记录 | 助手未绑定 MCP，或 `mcpMode` 仍为 `manual`；或模型只选了 `kb_list`/`kb_read` | 助手设置中重新勾选 `log-analyzer` 并设为自动；换 7B 级模型；提示词中强制“先调 tail_error / search_archive 取证” |
| 回答里的 `nginx.conf` 示例、端口与真实日志不符 | 模型只凭知识库生成，未取证 | 同上看审计日志；以 `tail_error` 返回的 `connect() failed (111: Connection refused)` 为准 |
| MCP 详情页显示未连接 | 隧道窗口关闭或 URL 写错 | 重新启动隧道；URL 为 `http://127.0.0.1:18000/mcp`，不要写 https |
| 知识库检索不到内容 | 目录未完成向量化，或嵌入模型未配置 | 等待“就绪”；确认嵌入模型为 bge-m3 |

## 模型选择建议

| 模型 | 工具调用稳定性 | 说明 |
|---|---|---|
| `qwen3.5:2b`（本地） | 一般 | 能调用工具但容易选错或只查知识库，需关闭思考并强化提示词 |
| `Qwen/Qwen2.5-7B-Instruct`（硅基流动） | 较好 | 工具选择更稳定，配置无需改动，仅切换助手模型 |
| `deepseek-ai/DeepSeek-V4.1-Flash`（硅基流动） | 好 | 适合复杂排障，注意 API 费用 |

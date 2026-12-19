"""端到端验证：本地 Ollama 模型 + 知识库检索 + MCP 工具编排。

用法：python agent_demo.py
依赖：Ollama(11434) 已启动、bge-m3 已拉取、SSH 隧道 127.0.0.1:18000 -> VM:8000 已开启
"""
import json
import math
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from mcp_client import MCP

sys.stdout.reconfigure(encoding="utf-8")

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen3.5:2b"
EMBED_MODEL = "bge-m3"
MCP_URL = "http://127.0.0.1:18000/mcp"
ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "log-analyzer" / "docs"
REPORT_DIR = ROOT / "reports"

SYSTEM_PROMPT = """你是 Linux 运维排障助手，负责分析日志并定位故障。
你可以调用只读工具获取服务器实时状态和历史日志。

必须遵守：
1. 先调用工具取证，再下结论，至少调用一个工具。
2. 结论必须引用具体的日志或命令输出作为证据。
3. 结合【知识库参考】中的排查手册给出处理步骤。
4. 用简洁中文回答，结构固定为：根因 / 证据 / 处理步骤。
5. 不要编造工具没有返回的信息。
"""


def http_json(url, payload, timeout=180):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def embed(texts):
    result = http_json(f"{OLLAMA}/api/embed", {"model": EMBED_MODEL, "input": texts})
    return result["embeddings"]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def build_kb():
    chunks = []
    for path in sorted(DOCS_DIR.glob("*.md")):
        title = path.stem
        section = ""
        buf = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                if buf:
                    chunks.append({"doc": path.name, "title": title, "section": section, "text": "\n".join(buf).strip()})
                section = line[3:].strip()
                buf = []
            else:
                buf.append(line)
        if buf:
            chunks.append({"doc": path.name, "title": title, "section": section, "text": "\n".join(buf).strip()})
    chunks = [c for c in chunks if c["text"]]
    vectors = embed([f"{c['title']} {c['section']}\n{c['text']}" for c in chunks])
    for c, v in zip(chunks, vectors):
        c["vector"] = v
    return chunks


def retrieve(kb, query, top_k=2, min_score=0.35):
    qv = embed([query])[0]
    scored = sorted(((cosine(qv, c["vector"]), c) for c in kb), key=lambda x: -x[0])
    hits = [(s, c) for s, c in scored[:top_k] if s >= min_score]
    return hits


def mcp_tools_to_ollama(tools):
    out = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
            },
        })
    return out


def run_scenario(mcp, ollama_tools, kb, question, max_steps=8):
    hits = retrieve(kb, question)
    kb_text = "\n\n".join(
        f"[{c['doc']} - {c['section']}] (相似度 {s:.2f})\n{c['text'][:700]}" for s, c in hits
    )
    system = SYSTEM_PROMPT + ("\n\n【知识库参考】\n" + kb_text if kb_text else "")
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
    trace = []
    started = time.time()
    answer = ""
    for step in range(max_steps):
        t0 = time.time()
        payload = {
            "model": MODEL,
            "messages": messages,
            "tools": ollama_tools,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2, "num_ctx": 8192},
        }
        resp = http_json(f"{OLLAMA}/api/chat", payload)
        msg = resp.get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if tool_calls:
            messages.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": tool_calls})
            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                if not isinstance(args, dict):
                    args = {}
                ct0 = time.time()
                try:
                    result = mcp.call(name, args)
                except Exception as exc:
                    result = f"[tool error] {exc}"
                trace.append({
                    "step": step + 1,
                    "tool": name,
                    "args": args,
                    "elapsed_ms": int((time.time() - ct0) * 1000),
                    "result_preview": result[:400],
                })
                messages.append({"role": "tool", "tool_name": name, "content": result[:6000]})
            continue
        answer = msg.get("content") or msg.get("thinking") or ""
        break
    return {
        "question": question,
        "rag_hits": [{"doc": c["doc"], "section": c["section"], "score": round(s, 3)} for s, c in hits],
        "trace": trace,
        "answer": answer.strip(),
        "steps": len(trace),
        "elapsed_s": round(time.time() - started, 1),
    }


def main():
    mcp = MCP(MCP_URL)
    tools = mcp.tools()
    ollama_tools = mcp_tools_to_ollama(tools)
    print(f"[setup] MCP tools={len(tools)}: {[t['name'] for t in tools]}")
    t0 = time.time()
    kb = build_kb()
    print(f"[setup] KB chunks={len(kb)} embedded in {time.time() - t0:.1f}s")

    questions = [
        "用户反馈 8088 端口访问全部返回 502，请排查根因并给出处理步骤。",
        "监控告警显示有分区磁盘使用率达到 100%，请确认是哪个分区、会有什么影响，并给出处理建议。",
    ]
    results = [run_scenario(mcp, ollama_tools, kb, q) for q in questions]

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "model": MODEL,
        "embedding": EMBED_MODEL,
        "mcp_tools": [t["name"] for t in tools],
        "results": results,
    }
    (REPORT_DIR / "demo_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [f"# 端到端验证报告", "", f"- 时间：{report['ts']}", f"- 模型：{MODEL}（Ollama 本地）", f"- 向量模型：{EMBED_MODEL}", f"- MCP 工具：{', '.join(report['mcp_tools'])}", ""]
    for i, r in enumerate(results, 1):
        md.append(f"## 场景 {i}：{r['question']}")
        md.append("")
        md.append("**知识库命中**：" + ("、".join(f"{h['doc']} / {h['section']}（{h['score']}）" for h in r["rag_hits"]) or "无"))
        md.append("")
        md.append(f"**工具调用 {r['steps']} 次，总耗时 {r['elapsed_s']}s**")
        md.append("")
        for t in r["trace"]:
            md.append(f"- 步骤 {t['step']}：`{t['tool']}({json.dumps(t['args'], ensure_ascii=False)})` → {t['elapsed_ms']}ms")
        md.append("")
        md.append("**最终回答**：")
        md.append("")
        md.append(r["answer"] or "（空）")
        md.append("")
    (REPORT_DIR / "demo_report.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:3000])


if __name__ == "__main__":
    main()

"""一键自检：Ollama 模型、隧道、MCP 工具、知识库文档、验证报告。

用法：python healthcheck.py
"""
import json
import sys
import urllib.request
from pathlib import Path

from mcp_client import MCP

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
OLLAMA = "http://127.0.0.1:11434"
MCP_URL = "http://127.0.0.1:18000/mcp"
EXPECTED_TOOLS = {
    "disk_usage", "top_processes", "service_status", "query_journal",
    "tail_error", "search_archive", "log_stats",
}

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def main():
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=5) as resp:
            models = [m["name"] for m in json.load(resp).get("models", [])]
        check("ollama reachable", True, f"{len(models)} models")
        check("chat model qwen3.5:2b", any(m.startswith("qwen3.5:2b") for m in models))
        check("embedding model bge-m3", any(m.startswith("bge-m3") for m in models))
    except Exception as exc:
        check("ollama reachable", False, str(exc))

    try:
        req = urllib.request.Request(
            f"{OLLAMA}/api/embed",
            data=json.dumps({"model": "bge-m3", "input": ["磁盘满了怎么办"]}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            emb = json.load(resp)["embeddings"][0]
        check("embedding works", len(emb) == 1024, f"dim={len(emb)}")
    except Exception as exc:
        check("embedding works", False, str(exc))

    try:
        mcp = MCP(MCP_URL)
        tools = {t["name"] for t in mcp.tools()}
        check("mcp tunnel reachable", True, f"{len(tools)} tools")
        missing = EXPECTED_TOOLS - tools
        check("mcp has 7 tools", not missing, "missing: " + ",".join(sorted(missing)) if missing else "all present")
        check("tool disk_usage", "Filesystem" in mcp.call("disk_usage"))
        check("tool log_stats", "共" in mcp.call("log_stats"))
        check("tool tail_error", isinstance(mcp.call("tail_error", {"lines": 2}), str))
    except Exception as exc:
        check("mcp tunnel reachable", False, str(exc))

    docs = list((ROOT / "log-analyzer" / "docs").glob("*.md"))
    check("runbooks >= 6", len(docs) >= 6, f"{len(docs)} files")
    check("demo report", (ROOT / "reports" / "demo_report.md").exists())

    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

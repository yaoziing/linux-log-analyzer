#!/usr/bin/env python3
"""日志分析 MCP Server：只读工具集，供 Cherry Studio / 本地模型调用。

启动：python mcp_server.py  （streamable-http，127.0.0.1:8000/mcp）
"""
import json
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mcp.server.mcpserver import MCPServer

BASE = Path("/opt/log-analyzer")
ARCHIVE_DIR = Path("/var/log/log-analyzer/archive")
AUDIT_FILE = BASE / "audit" / "audit.jsonl"
MAX_OUTPUT = 8192
TIMEOUT = 10
TZ = timezone(timedelta(hours=8))

SAFE_ARG = re.compile(r"^[A-Za-z0-9_.@:-]{1,64}$")
SINCE_RE = re.compile(
    r"^(?:-?[0-9]+(?:s|sec|m|min|h|hour|d|day)|"
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?: [0-9]{2}:[0-9]{2}(?::[0-9]{2})?)?)$"
)
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
PRIORITIES = {"emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"}
PRIORITY_ALIASES = {"error": "err", "warn": "warning", "critical": "crit", "emergency": "emerg"}

mcp = MCPServer(
    "log-analyzer",
    instructions=(
        "Linux 日志分析与故障排查工具集（只读）。"
        "排查原则：先用 disk_usage / service_status / query_journal 获取实时状态，"
        "再用 tail_error / search_archive 查看历史错误，最后结合知识库文档给出结论。"
        "每条结论都要附上命令输出或日志证据，不要猜测。"
    ),
)


def _audit(tool, args, code, elapsed_ms, output):
    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.now(TZ).isoformat(),
            "tool": tool,
            "args": args,
            "exit_code": code,
            "elapsed_ms": elapsed_ms,
            "output_preview": output[:200],
        }
        with AUDIT_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _run(tool, argv, timeout=TIMEOUT):
    started = time.time()
    code = -1
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, shell=False)
        output = (p.stdout or "") + (p.stderr or "")
        code = p.returncode
    except subprocess.TimeoutExpired:
        output = f"[timeout] 命令超过 {timeout}s 未返回"
        code = 124
    except FileNotFoundError:
        output = f"[error] 命令不存在: {argv[0]}"
        code = 127
    except Exception as exc:
        output = f"[error] {exc}"
        code = 1
    output = output.strip()
    if len(output) > MAX_OUTPUT:
        output = output[:MAX_OUTPUT] + "\n...[输出已截断]"
    _audit(tool, argv[1:], code, int((time.time() - started) * 1000), output)
    return output or "(无输出)"


def _load_archive(days=2, date=""):
    if date:
        files = [ARCHIVE_DIR / f"{date}.jsonl"]
    else:
        today = datetime.now(TZ).date()
        files = [ARCHIVE_DIR / f"{(today - timedelta(days=i)).isoformat()}.jsonl" for i in range(days)]
    events = []
    for p in files:
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                events.append(json.loads(line))
            except Exception:
                continue
    events.sort(key=lambda e: e.get("ts", ""))
    return events


@mcp.tool()
def disk_usage() -> str:
    """查看本机各分区磁盘使用率（df -hP），用于排查磁盘满。"""
    out = _run("disk_usage", ["df", "-hP", "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay", "-x", "nfs", "-x", "nfs4"])
    lines = [
        line for line in out.splitlines()
        if "/var/lib/kubelet" not in line and "overlay" not in line
    ]
    return "\n".join(lines)


@mcp.tool()
def top_processes(by: str = "cpu", n: int = 8) -> str:
    """查看资源占用最高的进程。by 可选 cpu 或 mem；n 为返回条数（1-30）。"""
    if by not in ("cpu", "mem"):
        return "参数错误：by 只能是 cpu 或 mem"
    n = max(1, min(int(n), 30))
    sort_key = "-%cpu" if by == "cpu" else "-%mem"
    out = _run("top_processes", ["ps", "-eo", "pid,user,%cpu,%mem,rss,comm,args", f"--sort={sort_key}"])
    return "\n".join(out.splitlines()[: n + 1])


@mcp.tool()
def service_status(service: str) -> str:
    """查看 systemd 服务状态，例如 nginx、mysqld、rsyslog。"""
    if not SAFE_ARG.match(service):
        return "参数错误：service 名称非法"
    return _run("service_status", ["systemctl", "status", service, "--no-pager", "-l", "-n", "20"])


@mcp.tool()
def query_journal(unit: str = "", since: str = "-1h", priority: str = "err", lines: int = 60) -> str:
    """查询 systemd 日志（journalctl）。unit 例如 nginx、mysqld，留空查全部；since 例如 -30min、-1h 或 2026-12-19 16:00；priority 为 err/warning/info 等；lines 为最大行数。"""
    if unit and not SAFE_ARG.match(unit):
        return "参数错误：unit 名称非法"
    priority = PRIORITY_ALIASES.get(priority, priority)
    if priority not in PRIORITIES:
        return "参数错误：priority 非法"
    if not SINCE_RE.match(since):
        return "参数错误：since 仅支持 -30min / -1h 或 YYYY-MM-DD HH:MM 格式"
    n = max(1, min(int(lines), 200))
    argv = ["journalctl", "--no-pager", "-o", "short-iso", "-p", priority, "--since", since, "-n", str(n)]
    if unit:
        argv += ["-u", unit]
    return _run("query_journal", argv)


@mcp.tool()
def tail_error(service: str = "", lines: int = 30) -> str:
    """读取归档日志中最新的错误/告警事件。service 可填 nginx、mysql，留空表示全部服务；lines 为返回条数。"""
    if service and not SAFE_ARG.match(service):
        return "参数错误：service 非法"
    n = max(1, min(int(lines), 100))
    events = _load_archive(days=2)
    if service:
        events = [e for e in events if e.get("service") == service]
    events = [e for e in events if e.get("level") in ("error", "critical", "warning")]
    events = events[-n:]
    if not events:
        return "最近 2 天归档中没有匹配的错误事件"
    return "\n".join(f"{e['ts']} [{e['service']}] {e['level']}: {e['msg'][:300]}" for e in events)


@mcp.tool()
def search_archive(keyword: str = "", service: str = "", date: str = "", limit: int = 15) -> str:
    """在归档日志中检索并按错误指纹聚合。keyword 为关键字（如 timeout、Connection refused）；service 可选 nginx/mysql；date 为 YYYY-MM-DD，留空查最近 2 天；limit 为返回的指纹种类数。"""
    if date and not DATE_RE.match(date):
        return "参数错误：date 格式应为 YYYY-MM-DD"
    if service and not SAFE_ARG.match(service):
        return "参数错误：service 非法"
    if len(keyword) > 100:
        return "参数错误：keyword 过长"
    limit = max(1, min(int(limit), 50))
    events = _load_archive(date=date)
    kw = keyword.lower()
    matched = []
    for e in events:
        if service and e.get("service") != service:
            continue
        if kw and kw not in (e.get("msg", "") + " " + e.get("fingerprint", "")).lower():
            continue
        matched.append(e)
    if not matched:
        return "归档中没有匹配的日志"
    groups = {}
    for e in matched:
        g = groups.setdefault(e.get("fingerprint_id", "?"), {"count": 0, "last": e, "sample": e.get("fingerprint", "")})
        g["count"] += 1
        g["last"] = e
    ranked = sorted(groups.values(), key=lambda g: g["last"].get("ts", ""), reverse=True)[:limit]
    lines = [f"匹配 {len(matched)} 条，聚合为 {len(groups)} 类（展示最近 {len(ranked)} 类）："]
    for g in ranked:
        e = g["last"]
        lines.append(f"- [{e.get('ts')}] {e.get('service')} {e.get('level')} x{g['count']} | {g['sample'][:200]}")
    return "\n".join(lines)


@mcp.tool()
def log_stats(date: str = "") -> str:
    """统计归档日志中每个服务、每个级别的数量，用于快速总览。date 为 YYYY-MM-DD，留空查最近 2 天。"""
    if date and not DATE_RE.match(date):
        return "参数错误：date 格式应为 YYYY-MM-DD"
    events = _load_archive(date=date)
    if not events:
        return "归档为空"
    stats = {}
    for e in events:
        k = (e.get("service", "?"), e.get("level", "?"))
        stats[k] = stats.get(k, 0) + 1
    lines = [f"共 {len(events)} 条事件（{events[0]['ts'][:10]} ~ {events[-1]['ts'][:10]}）"]
    for (svc, lvl), cnt in sorted(stats.items(), key=lambda x: -x[1]):
        lines.append(f"- {svc} / {lvl}: {cnt}")
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8000)

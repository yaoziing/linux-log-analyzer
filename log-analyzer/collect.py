#!/usr/bin/env python3
"""日志采集与结构化归档。

数据源：
  - /var/log/nginx/error.log
  - /var/log/mysql/error.log
  - journalctl -p err（systemd 单元错误）

输出：/var/log/log-analyzer/archive/YYYY-MM-DD.jsonl
状态：/opt/log-analyzer/state/offsets.json（按 inode + offset 增量读取）
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path("/opt/log-analyzer")
ARCHIVE_DIR = Path("/var/log/log-analyzer/archive")
STATE_FILE = BASE / "state" / "offsets.json"
RETENTION_DAYS = 7
MAX_FIRST_READ = 2 * 1024 * 1024
TZ = timezone(timedelta(hours=8))
HOST = os.uname().nodename

NGINX_RE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \[(\w+)\] (.*)$")
MYSQL_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?)\s+"
    r"(?:\d+\s+)?\[(\w+)\]\s+(.*)$"
)
LEVEL_MAP = {
    "warn": "warning", "warning": "warning", "error": "error", "err": "error",
    "crit": "critical", "critical": "critical", "emerg": "critical", "alert": "critical",
    "notice": "info", "info": "info", "note": "info", "system": "info", "debug": "debug",
}
PRIORITY = {"0": "critical", "1": "critical", "2": "critical", "3": "error",
            "4": "warning", "5": "info", "6": "info", "7": "debug"}

SOURCES = [
    ("nginx", Path("/var/log/nginx/error.log"), "nginx"),
    ("mysql", Path("/var/log/mysql/mysqld.log"), "mysql"),
]


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def fingerprint(msg):
    s = re.sub(r"\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:?\d{2}|Z)?", "<TS>", msg)
    s = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "<IP>", s)
    s = re.sub(r"\b0x[0-9a-fA-F]+\b", "<HEX>", s)
    s = re.sub(r"\b[0-9a-fA-F]{8,}\b", "<HEX>", s)
    s = re.sub(r"\b\d+(?:\.\d+)?\b", "<N>", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:240]


def make_event(ts, service, level, msg, source):
    fp = fingerprint(msg)
    eid = hashlib.md5(f"{service}|{fp}".encode()).hexdigest()[:12]
    return {
        "ts": ts, "host": HOST, "service": service, "level": level,
        "msg": msg[:500], "fingerprint": fp, "fingerprint_id": eid,
        "source": source,
    }


def parse_nginx(ts_raw, level_raw, msg):
    dt = datetime.strptime(ts_raw, "%Y/%m/%d %H:%M:%S").replace(tzinfo=TZ)
    return dt.isoformat(), LEVEL_MAP.get(level_raw.lower(), "error"), msg


def parse_mysql(ts_raw, level_raw, msg):
    try:
        dt = datetime.fromisoformat(ts_raw.replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        dt = datetime.strptime(ts_raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(), LEVEL_MAP.get(level_raw.lower(), "info"), msg


def read_new_lines(path, state):
    if not path.exists():
        return []
    st = path.stat()
    prev = state.get(str(path))
    offset = 0
    skip_first = False
    if prev and prev.get("inode") == st.st_ino and 0 <= prev.get("offset", 0) <= st.st_size:
        offset = prev["offset"]
    elif st.st_size > MAX_FIRST_READ:
        offset = st.st_size - MAX_FIRST_READ
        skip_first = True
    with path.open("r", encoding="utf-8", errors="replace") as f:
        if offset:
            f.seek(offset)
            if skip_first:
                f.readline()
        lines = f.readlines()
        new_offset = f.tell()
    state[str(path)] = {"inode": st.st_ino, "offset": new_offset}
    return lines


def collect_files(state, events):
    for service, path, parser in SOURCES:
        regex = NGINX_RE if parser == "nginx" else MYSQL_RE
        for line in read_new_lines(path, state):
            line = line.rstrip("\n")
            if not line.strip():
                continue
            m = regex.match(line)
            if not m:
                continue
            ts, level, msg = (parse_nginx if parser == "nginx" else parse_mysql)(*m.groups())
            if level == "info":
                continue
            events.append(make_event(ts, service, level, msg, f"file:{path}"))


def _msg_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        try:
            return bytes(value).decode("utf-8", errors="replace")
        except Exception:
            return str(value)
    return str(value)


def collect_journal(state, events):
    now = int(time.time())
    last_us = int(state.get("_journal_last_us", 0))
    since = max(last_us // 1_000_000 - 5, now - 86400) if last_us else now - 900
    cmd = ["journalctl", "-p", "err", "-o", "json", "--no-pager", f"--since=@{since}"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30, shell=False).stdout
    except Exception as exc:
        print(f"[warn] journalctl failed: {exc}", file=sys.stderr)
        return
    new_last = last_us
    for line in out.splitlines():
        try:
            j = json.loads(line)
            us = int(j.get("__REALTIME_TIMESTAMP", "0"))
        except Exception:
            continue
        if us <= last_us:
            continue
        new_last = max(new_last, us)
        unit = j.get("_SYSTEMD_UNIT") or j.get("SYSLOG_IDENTIFIER") or "system"
        service = re.sub(r"\.service$", "", str(unit))[:40]
        if service.startswith("log-analyzer"):
            continue
        level = PRIORITY.get(str(j.get("PRIORITY", "3")), "error")
        ts = datetime.fromtimestamp(us / 1_000_000, TZ).isoformat()
        msg = _msg_text(j.get("MESSAGE", "")).strip()
        if not msg:
            continue
        events.append(make_event(ts, service, level, msg, "journald"))
    state["_journal_last_us"] = new_last


def dedup(events):
    """保留全部文件源事件；journald 事件若与同分钟同指纹的文件事件重复则丢弃。"""
    seen_file = set()
    out = []
    for e in events:
        key = (e["service"], e["fingerprint_id"], e["ts"][:16])
        if e["source"] == "journald":
            if key in seen_file:
                continue
            out.append(e)
        else:
            seen_file.add(key)
            out.append(e)
    return out


def cleanup():
    cutoff = time.time() - RETENTION_DAYS * 86400
    for p in ARCHIVE_DIR.glob("*.jsonl"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def main():
    state = load_state()
    events = []
    collect_files(state, events)
    collect_journal(state, events)
    events = dedup(events)
    events.sort(key=lambda e: e["ts"])

    by_day = {}
    for e in events:
        by_day.setdefault(e["ts"][:10], []).append(e)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    for day, evs in by_day.items():
        with (ARCHIVE_DIR / f"{day}.jsonl").open("a", encoding="utf-8") as f:
            for e in evs:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")

    save_state(state)
    cleanup()

    summary = {"ts": datetime.now(TZ).isoformat(), "events": len(events), "by_service": {}, "by_level": {}}
    for e in events:
        summary["by_service"][e["service"]] = summary["by_service"].get(e["service"], 0) + 1
        summary["by_level"][e["level"]] = summary["by_level"].get(e["level"], 0) + 1
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

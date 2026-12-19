"""Minimal MCP streamable-HTTP client (JSON-RPC over HTTP, no third-party deps)."""
import json
import urllib.request


class MCP:
    def __init__(self, url):
        self.url = url
        self.session = None
        self.id = 0
        self.server = None
        self.init()

    def _post(self, payload):
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self.session:
            req.add_header("Mcp-Session-Id", self.session)
        with urllib.request.urlopen(req, timeout=60) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session = sid
            return resp.read().decode("utf-8", "replace")

    @staticmethod
    def _parse(body):
        msgs = []
        if not body.strip():
            return msgs
        if body.lstrip().startswith("{"):
            try:
                msgs.append(json.loads(body))
            except json.JSONDecodeError:
                pass
            return msgs
        for block in body.split("\n\n"):
            data_lines = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
            if data_lines:
                try:
                    msgs.append(json.loads("\n".join(data_lines)))
                except json.JSONDecodeError:
                    pass
        return msgs

    def request(self, method, params=None):
        self.id += 1
        payload = {"jsonrpc": "2.0", "id": self.id, "method": method}
        if params is not None:
            payload["params"] = params
        body = self._post(payload)
        for msg in self._parse(body):
            if msg.get("id") == self.id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result")
        raise RuntimeError(f"no response for {method}: {body[:300]}")

    def notify(self, method, params=None):
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._post(payload)

    def init(self):
        self.server = self.request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "log-analyzer-demo", "version": "0.1"},
        })
        self.notify("notifications/initialized")
        return self.server

    def tools(self):
        return self.request("tools/list").get("tools", [])

    def call(self, name, arguments=None):
        result = self.request("tools/call", {"name": name, "arguments": arguments or {}})
        parts = []
        for item in result.get("content", []):
            if item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "\n".join(parts)

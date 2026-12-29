#!/usr/bin/env python3
"""标准 MCP 客户端协议层连通性自检（双 header + initialize + tools/list + datapack_list）。

边界：本脚本只证明「标准 MCP 客户端协议层已与真实 Meko Cloud 3.2.4 握手并可列工具/列 datapack」；
**不等于** Claude Code / Cursor / Codex / OpenCode / Kiro 等任何第三方编码工具已连接或已产出代码。
API key 仅从环境变量 MEKO_API_KEY 读取，不打印、不落盘、不写进仓库。
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

URL = "https://mcp.mekodata.ai/mcp"
USER_AGENT = "meko-mcp-installer/1.0"
PROTOCOL_VERSION = "2025-06-18"
ROOT = Path(__file__).resolve().parents[1]


class ProtocolProbeError(RuntimeError):
    pass


def build_headers(api_key: str) -> dict[str, str]:
    if not api_key:
        raise ProtocolProbeError("MEKO_API_KEY is required; no fallback, no credential in files")
    return {
        "Authorization": "Bearer " + api_key,
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
    }


def redact(text: str, api_key: str = "") -> str:
    out = text
    if api_key:
        out = out.replace(api_key, "<REDACTED>")
    return re.sub(r"mko_tkn_[A-Za-z0-9_-]{20,}", "<REDACTED>", out)


def tool_payload(resp: dict[str, Any]) -> Any:
    """解析 MCP tools/call 的 content[0].text（可能是 JSON 字符串）。"""
    content = resp.get("result", {}).get("content", [])
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            txt = item.get("text", "")
            try:
                return json.loads(txt)
            except json.JSONDecodeError:
                return txt
    return resp.get("result", {})


def evaluate(init: dict[str, Any], tools_resp: dict[str, Any], packs_resp: dict[str, Any],
             session_id: str | None, conversation_created: bool = False) -> dict[str, Any]:
    tools = tools_resp.get("result", {}).get("tools", [])
    packs_raw = tool_payload(packs_resp)
    packs = packs_raw if isinstance(packs_raw, list) else (packs_raw.get("datapacks", []) if isinstance(packs_raw, dict) else [])
    enabled = tools_resp.get("result", {}).get("protocolVersion") or init.get("result", {}).get("protocolVersion")
    server_info = dict(init.get("result", {}).get("serverInfo") or {})
    server_info.pop("icons", None)  # 不把 base64 图标写进公开回执
    checks = {
        "protocol_version_ok": enabled == PROTOCOL_VERSION or init.get("result", {}).get("protocolVersion") == PROTOCOL_VERSION,
        "conversation_created": conversation_created,
        "tools_listed": len(tools) >= 40,
        "datapacks_listed": len(packs) >= 1,
        "server_info_present": bool(server_info),
    }
    return {
        "checks": checks,
        "all_pass": all(checks.values()),
        "protocol_version": PROTOCOL_VERSION,
        "session_established": bool(session_id),
        "session_note": "server may be stateless; initialize + notifications/initialized handshake still verified",
        "server_info": server_info,
        "tool_count": len(tools),
        "datapack_count": len(packs),
        "datapacks": [{"datapack_id": p.get("datapack_id"), "datapack_name": p.get("datapack_name")}
                      for p in packs if isinstance(p, dict)],
        "verification_boundary": ("standard MCP client protocol layer + real Meko Cloud 3.2.4 verified; "
                                  "NO third-party coding agent (Claude Code/Cursor/Codex/OpenCode/Kiro) verified"),
    }


def parse_mcp_response(raw: str) -> dict[str, Any]:
    """支持 JSON 与 SSE data: 行两种 MCP Streamable HTTP 响应。"""
    raw = raw.strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        return json.loads(raw)
    for line in raw.splitlines():
        if line.startswith("data:"):
            cand = line[5:].strip()
            if cand and cand != "[DONE]":
                try:
                    return json.loads(cand)
                except json.JSONDecodeError:
                    continue
    raise ProtocolProbeError("MCP returned an unparseable response")


def _post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int = 30) -> tuple[dict[str, Any], str | None]:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            hdrs = {k.lower(): v for k, v in getattr(r, "headers", {}).items()}
            sid = hdrs.get("mcp-session-id")
    except urllib.error.HTTPError as exc:
        # 只报状态码，不回显响应体（避免服务端回显 token）
        raise ProtocolProbeError(f"MCP HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise ProtocolProbeError(f"MCP unreachable: {exc.reason}") from None
    return parse_mcp_response(raw), sid


def probe(url: str = URL, api_key: str | None = None) -> dict[str, Any]:
    key = api_key if api_key is not None else os.environ.get("MEKO_API_KEY", "")
    headers = build_headers(key)
    init, sid = _post(url, headers, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                     "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                                "clientInfo": {"name": "traceloom-protocol-probe", "version": "1.0"}}})
    if sid:
        headers["Mcp-Session-Id"] = sid
    _post(url, headers, {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    tools_resp, _ = _post(url, headers, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    conv_resp, _ = _post(url, headers, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                        "params": {"name": "conversation_create", "arguments": {"session_id": "traceloom-protocol-probe"}}})
    conv = tool_payload(conv_resp)
    conv_id = str(conv.get("id") or conv.get("conversation_id") or "") if isinstance(conv, dict) else ""
    if not conv_id:
        raise ProtocolProbeError("conversation_create did not return conversation_id")
    packs_resp, _ = _post(url, headers, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                         "params": {"name": "datapack_list", "arguments": {"conversation_id": conv_id}}})
    result = evaluate(init, tools_resp, packs_resp, sid, conversation_created=True)
    result["endpoint"] = url
    result["required_headers"] = ["Authorization: Bearer <redacted>", f"User-Agent: {USER_AGENT}"]
    result["conversation_id"] = conv_id
    return result


def main() -> int:
    try:
        r = probe()
    except ProtocolProbeError as exc:
        print(f"MCP_PROTOCOL_PROBE FAIL: {exc}", file=sys.stderr)
        return 2
    out = ROOT / "output" / "mcp_protocol_probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    safe = redact(json.dumps(r, indent=2, sort_keys=True, ensure_ascii=False), os.environ.get("MEKO_API_KEY", ""))
    out.write_text(safe + "\n", encoding="utf-8")
    print(f"MCP_PROTOCOL_PROBE {'PASS' if r['all_pass'] else 'FAIL'} "
          f"headers=2 tools={r['tool_count']} datapacks={r['datapack_count']} "
          f"session={r['session_established']} boundary=protocol_only")
    return 0 if r["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

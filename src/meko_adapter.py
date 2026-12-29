"""TraceLoom · Meko 统一工具面适配器（Python 3.12 标准库，零第三方依赖）。

设计依据：
- Meko 官方 MCP Server 参考（docs.mekodata.ai/reference/mcp-server/、use-meko/connect/）
- 2026-12-29 真实 Meko Cloud 3.2.4 一手 tools/list（49 工具）与实跑回执

- LocalBackend：确定性镜像实现，用于离线测试/演示；**不等于**真实 Meko Cloud 集成。
- MekoCloudBackend：真实 MCP HTTP JSON-RPC 调用 https://mcp.mekodata.ai/mcp；
  API key 仅从环境变量 MEKO_API_KEY 读取，绝不打印/落盘，失败显式报错、不静默回退 local。
- 遵守 v2.1.0：所有工具调用均不发送已废弃的工具级 scope 参数。
- 真实 3.2.4 强制 conversation_id 与 datapack UUID；本适配器把真实结构规范化为
  TraceLoom 内部统一契约，使同一业务层可跑在 local 与 meko-cloud 两个后端上。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"

FREE_QUOTA = {
    "conversation_turns": 1000,
    "memory_adds": 10000,
    "memory_searches": 1000,
    "context_searches": 1000,
    "knowledge_base_searches": 1000,
}

_PRIORITY_WEIGHT = {"P0": 1.20, "P1": 1.00, "P2": 0.80}
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


class MekoBackendError(RuntimeError):
    """后端不可用或鉴权失败，严禁静默回退。"""


class FreeTierLimitError(MekoBackendError):
    """模拟 Meko Free 配额耗尽（free_tier_limit_reached）。"""

    def __init__(self, metric_name: str):
        super().__init__(f"free_tier_limit_reached: {metric_name}")
        self.metric_name = metric_name


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tokens(text: str) -> set[str]:
    """确定性词元：英文/数字词 + 中文 2-gram。"""
    raw = text.lower()
    words = set(re.findall(r"[a-z0-9_]+", raw))
    cjk = re.findall(r"[\u4e00-\u9fff]+", raw)
    for chunk in cjk:
        if len(chunk) == 1:
            words.add(chunk)
        else:
            words.update(chunk[i : i + 2] for i in range(len(chunk) - 1))
    return words


def _trigrams(text: str) -> set[str]:
    compact = re.sub(r"\s+", "", text.lower())
    return {compact[i : i + 3] for i in range(max(0, len(compact) - 2))}


def score_relevance(query: str, text: str, metadata: dict[str, Any] | None = None) -> float:
    """关键词 + 字符 3-gram 混合打分，归一化到 [0,1]，完全确定性。"""
    q_words, t_words = _tokens(query), _tokens(text)
    q_tri, t_tri = _trigrams(query), _trigrams(text)
    word_part = len(q_words & t_words) / max(1, len(q_words))
    tri_part = len(q_tri & t_tri) / max(1, len(q_tri))
    base = 0.70 * word_part + 0.30 * tri_part
    weight = _PRIORITY_WEIGHT.get(((metadata or {}).get("priority") or "").upper(), 1.0)
    return round(min(1.0, base * weight), 6)


def match_quality(score: float) -> str:
    if score >= 0.60:
        return "high"
    if score >= 0.30:
        return "mid"
    return "low"


def _hint(buckets: dict[str, list[dict[str, Any]]]) -> str:
    if all(not v for v in buckets.values()):
        return "No matching context found; consider adding conventions via memory_add."
    best = max((r["score"] for rows in buckets.values() for r in rows), default=0.0)
    if best < 0.30:
        return "Weak match; the current release runbook or convention may be missing."
    return "Relevant context retrieved; cite evidence_ids in the decision trace."


class MekoBackend:
    """统一工具面（方法名与官方 MCP 工具对齐）。"""

    def context_search(self, query: str, datapack_id: str = "default", limit: int = 10, force_source: str = "auto") -> dict[str, Any]:
        raise NotImplementedError

    def memory_add(self, text: str, agent_id: str = "meko_agent", datapack_id: str = "default", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        raise NotImplementedError

    def memory_search(self, query: str, agent_id: str = "meko_agent", datapack_id: str = "default", limit: int = 10) -> list[dict[str, Any]]:
        raise NotImplementedError

    def conversation_create(self, session_id: str, agent_id: str = "meko_agent", datapack_id: str = "default", title: str = "") -> dict[str, Any]:
        raise NotImplementedError

    def conversation_add_message(self, conversation_id: str, input: str, output: str, agent_id: str = "meko_agent",
                                 reasoning: str = "", plan: list[str] | None = None, seed: str = "") -> dict[str, Any]:
        raise NotImplementedError

    def conversation_get(self, conversation_id: str, agent_id: str = "meko_agent", include_messages: bool = True) -> dict[str, Any]:
        raise NotImplementedError

    def track_token_usage(self, conversation_id: str, name: str, input_tokens: int, output_tokens: int, model: str = "deterministic") -> dict[str, Any]:
        raise NotImplementedError

    def artifact_put(self, filename: str, content: bytes, content_type: str = "text/plain") -> dict[str, Any]:
        raise NotImplementedError

    def artifact_get(self, content_hash: str) -> dict[str, Any]:
        raise NotImplementedError

    def knowledge_add(self, text: str, doc_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        raise NotImplementedError

    def selflearning_status(self, datapack_id: str = "", last: str = "", conversation_id: str = "") -> dict[str, Any]:
        raise NotImplementedError

    def selflearning_query_log(self, band: str = "all", last: str = "7d", page: int = 1,
                               datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        raise NotImplementedError

    def selflearning_shortfalls(self, todo_id: str, datapack_id: str = "", last: str = "",
                                page: int = 1, conversation_id: str = "") -> dict[str, Any]:
        raise NotImplementedError

    def selflearning_verify(self, log_id: str = "", test_prompt_id: str = "",
                            datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        raise NotImplementedError


class LocalBackend(MekoBackend):
    """Meko 工具面的离线确定性镜像（内存态，可序列化快照）。"""

    def __init__(self, datapack_id: str = "traceloom-datapack"):
        self.default_datapack = datapack_id
        self.memories: list[dict[str, Any]] = []
        self.knowledge_base: list[dict[str, Any]] = []
        self.conversations: dict[str, dict[str, Any]] = {}
        self.artifacts: dict[str, dict[str, Any]] = {}
        self.token_usage: list[dict[str, Any]] = []
        self.query_log: list[dict[str, Any]] = []
        self.usage: dict[str, int] = {k: 0 for k in FREE_QUOTA}

    def _check_quota(self, metric: str) -> None:
        self.usage[metric] = self.usage.get(metric, 0) + 1
        if self.usage[metric] > FREE_QUOTA[metric]:
            raise FreeTierLimitError(metric)

    def _rank(self, query: str, rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        scored = []
        for row in rows:
            text = row.get("text") or row.get("content") or ""
            s = score_relevance(query, text, row.get("metadata"))
            if s > 0:
                scored.append({"id": row["id"], "text": text, "score": s,
                               "match_quality": match_quality(s), "metadata": row.get("metadata", {})})
        scored.sort(key=lambda r: (-r["score"], r["id"]))
        return scored[:limit]

    def memory_add(self, text: str, agent_id: str = "meko_agent", datapack_id: str = "default", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        self._check_quota("memory_adds")
        mid = "mem_" + _sha256(f"{datapack_id}|{agent_id}|{text}")[:16]
        row = {"id": mid, "text": text, "agent_id": agent_id, "datapack_id": datapack_id,
               "metadata": dict(metadata or {})}
        if not any(m["id"] == mid for m in self.memories):
            self.memories.append(row)
        return {"memory_id": mid, "stored": True}

    def knowledge_add(self, text: str, doc_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        row = {"id": doc_id, "content": text, "metadata": dict(metadata or {})}
        self.knowledge_base.append(row)
        return {"document_id": doc_id, "stored": True}

    def memory_search(self, query: str, agent_id: str = "meko_agent", datapack_id: str = "default", limit: int = 10) -> list[dict[str, Any]]:
        self._check_quota("memory_searches")
        rows = [m for m in self.memories if m["datapack_id"] == datapack_id]
        return self._rank(query, rows, limit)

    def context_search(self, query: str, datapack_id: str = "default", limit: int = 10, force_source: str = "auto") -> dict[str, Any]:
        self._check_quota("context_searches")
        buckets: dict[str, list[dict[str, Any]]] = {"memory": [], "knowledge_base": [], "conversation": []}
        if force_source in ("auto", "memory"):
            buckets["memory"] = self._rank(query, [m for m in self.memories if m["datapack_id"] == datapack_id], limit)
        if force_source in ("auto", "knowledge_base"):
            buckets["knowledge_base"] = self._rank(query, self.knowledge_base, limit)
        if force_source in ("auto", "conversation"):
            convo_rows = []
            for convo in self.conversations.values():
                if convo["datapack_id"] != datapack_id:
                    continue
                for msg in convo["messages"]:
                    convo_rows.append({"id": msg["message_id"], "text": f"{msg['input']} {msg['output']}", "metadata": {}})
            buckets["conversation"] = self._rank(query, convo_rows, limit)
        top = max((r["score"] for rows in buckets.values() for r in rows), default=0.0)
        band = "high" if top >= 0.7 else ("mid" if top >= 0.35 else "low")
        self.query_log.append({"id": hashlib.sha256(f"{query}|{len(self.query_log)}".encode("utf-8")).hexdigest(),
                               "query": query, "band": band, "best_score": top,
                               "result_count": sum(len(r) for r in buckets.values()),
                               "reason": None if band == "high" else "partial_match",
                               "category": None if band == "high" else "coverage",
                               "todos": [] if band == "high" else ["add_context"]})
        return {"buckets": buckets, "best_score": top, "match_quality": match_quality(top),
                "agent_hint": _hint(buckets)}

    def selflearning_status(self, datapack_id: str = "", last: str = "", conversation_id: str = "") -> dict[str, Any]:
        rows = self.query_log
        high = sum(1 for r in rows if r["band"] == "high")
        weak = [r for r in rows if r["band"] != "high"]
        return {"datapack_id": datapack_id or self.default_datapack, "window": {"last": last or "14d"},
                "quality": {"pct": round(100.0 * high / len(rows), 2) if rows else 100.0,
                            "potential_pct": 100, "searches": len(rows), "high": high},
                "todos": [{"id": "add_context", "group": "improve",
                           "state": "todo" if weak else "done", "searches": len(weak),
                           "points": len(weak) * 9, "shortfall": [{"field": "category", "op": "eq", "value": "coverage"}],
                           "examples": [{"log_id": r["id"], "label": r["query"][:120], "count": 1} for r in weak[:5]]}]}

    def selflearning_query_log(self, band: str = "all", last: str = "7d", page: int = 1,
                               datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        wanted = set(band.split(",")) if band != "all" else {"low", "mid", "high"}
        rows = [r for r in self.query_log if r["band"] in wanted]
        start = (page - 1) * 10
        return {"datapack_id": datapack_id or self.default_datapack, "band": band, "last": last,
                "page": page, "page_size": 10, "total": len(rows), "has_more": len(rows) > start + 10,
                "rows": rows[start:start + 10]}

    def selflearning_shortfalls(self, todo_id: str, datapack_id: str = "", last: str = "",
                                page: int = 1, conversation_id: str = "") -> dict[str, Any]:
        rows = [r for r in self.query_log if todo_id in r["todos"]]
        start = (page - 1) * 10
        return {"todo_id": todo_id, "datapack_id": datapack_id or self.default_datapack,
                "page": page, "total": len(rows), "rows": rows[start:start + 10]}

    def selflearning_verify(self, log_id: str = "", test_prompt_id: str = "",
                            datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        if bool(log_id) == bool(test_prompt_id):
            raise MekoBackendError("selflearning_verify requires exactly one of log_id or test_prompt_id")
        row = next((r for r in self.query_log if r["id"] == log_id or r["id"] == test_prompt_id), None)
        if row is None:
            raise MekoBackendError("selflearning_verify log_id not found")
        after = self._rank(row["query"], self.memories + self.knowledge_base, 10)
        after_band = "high" if (after[0]["score"] if after else 0.0) >= 0.7 else ("mid" if (after[0]["score"] if after else 0.0) >= 0.35 else "low")
        return {"log_id": row["id"], "band_before": row["band"],
                "band_after": after_band, "improved": after_band == "high" and row["band"] != "high",
                "source": "local_deterministic_mirror"}

    def conversation_create(self, session_id: str, agent_id: str = "meko_agent", datapack_id: str = "default", title: str = "") -> dict[str, Any]:
        cid = "conv_" + _sha256(f"{datapack_id}|{session_id}")[:16]
        if cid not in self.conversations:
            self.conversations[cid] = {"conversation_id": cid, "session_id": session_id,
                                       "agent_id": agent_id, "datapack_id": datapack_id,
                                       "title": title or session_id, "messages": [], "token_usage": []}
        return {"conversation_id": cid, "reused": len(self.conversations[cid]["messages"]) > 0}

    def conversation_add_message(self, conversation_id: str, input: str, output: str, agent_id: str = "meko_agent",
                                 reasoning: str = "", plan: list[str] | None = None, seed: str = "") -> dict[str, Any]:
        self._check_quota("conversation_turns")
        if conversation_id not in self.conversations:
            raise MekoBackendError(f"conversation not found: {conversation_id}")
        key = seed or f"{conversation_id}|{len(self.conversations[conversation_id]['messages'])}|{input}|{output}"
        mid = "msg_" + _sha256(key)[:16]
        msg = {"message_id": mid, "input": input, "output": output, "agent_id": agent_id,
               "reasoning": reasoning, "plan": list(plan or []), "seed": seed}
        self.conversations[conversation_id]["messages"].append(msg)
        return {"message_id": mid, "turns": len(self.conversations[conversation_id]["messages"])}

    def conversation_get(self, conversation_id: str, agent_id: str = "meko_agent", include_messages: bool = True) -> dict[str, Any]:
        if conversation_id not in self.conversations:
            raise MekoBackendError(f"conversation not found: {conversation_id}")
        convo = dict(self.conversations[conversation_id])
        if not include_messages:
            convo.pop("messages", None)
        return convo

    def track_token_usage(self, conversation_id: str, name: str, input_tokens: int, output_tokens: int, model: str = "deterministic") -> dict[str, Any]:
        if conversation_id not in self.conversations:
            raise MekoBackendError(f"conversation not found: {conversation_id}")
        entry = {"conversation_id": conversation_id, "name": name, "input_tokens": input_tokens,
                 "output_tokens": output_tokens, "total_tokens": input_tokens + output_tokens, "model": model}
        self.conversations[conversation_id]["token_usage"].append(entry)
        self.token_usage.append(entry)
        return entry

    def artifact_put(self, filename: str, content: bytes, content_type: str = "text/plain") -> dict[str, Any]:
        digest = hashlib.sha256(content).hexdigest()
        if digest not in self.artifacts:
            self.artifacts[digest] = {"filename": filename, "content_base64": base64.b64encode(content).decode("ascii"),
                                      "content_type": content_type, "size": len(content)}
        return {"content_hash": digest, "filename": filename, "size": len(content), "already_uploaded": False}

    def artifact_get(self, content_hash: str) -> dict[str, Any]:
        if content_hash not in self.artifacts:
            raise MekoBackendError(f"artifact not found: {content_hash}")
        row = dict(self.artifacts[content_hash])
        row["content"] = base64.b64decode(row["content_base64"]).decode("utf-8")
        return row

    def snapshot(self) -> dict[str, Any]:
        return {"memories": len(self.memories), "knowledge_base": len(self.knowledge_base),
                "conversations": len(self.conversations), "artifacts": len(self.artifacts),
                "token_usage": len(self.token_usage), "quota": dict(self.usage)}


class MekoCloudBackend(MekoBackend):
    """真实 Meko Cloud MCP 客户端（MCP 2025-06-18 / Streamable HTTP / 3.2.4 工具面）。

    一手依据 docs.mekodata.ai/use-meko/connect/ 与 3.2.4 tools/list：
    - 必须同时带 Authorization: Bearer <mko_tkn_...> 与 User-Agent: meko-mcp-installer/1.0
    - 通过 initialize + notifications/initialized 建立会话并复用 Mcp-Session-Id（服务端可无状态）
    - 几乎所有工具强制 conversation_id；datapack_id 必须是 UUID
    - conversation_add_message 最终一致；conversation_get 要求 agent_id 与创建者一致
    失败显式报错、绝不回退 local；任何异常与输出均不回显 API key 或 S3 预签名凭据。
    """

    USER_AGENT = "meko-mcp-installer/1.0"
    PROTOCOL_VERSION = "2025-06-18"

    def __init__(self, api_key: str | None = None, url: str = MEKO_MCP_URL, timeout: int = 30):
        self.api_key = api_key if api_key is not None else os.environ.get("MEKO_API_KEY", "")
        self.url = url
        self.timeout = timeout
        self.session_id: str | None = None
        self._initialized = False
        self._request_id = 0
        self._active_conversation_id: str | None = None
        self._conversation_owner: dict[str, str] = {}
        self._datapack_uuid: str | None = None
        if not self.api_key:
            raise MekoBackendError("MEKO_API_KEY is required for meko-cloud backend (do not fall back to local)")

    def _headers(self) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "User-Agent": self.USER_AGENT,
                   "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": self.PROTOCOL_VERSION}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _post(self, payload: dict[str, Any], method_label: str) -> tuple[Any, dict[str, str]]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, method="POST", headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                headers = {k.lower(): v for k, v in getattr(resp, "headers", {}).items()}
        except urllib.error.HTTPError as exc:
            # 只报状态码，不回显响应体（避免服务端回显 token）
            raise MekoBackendError(f"Meko MCP HTTP {exc.code} on {method_label}") from None
        except urllib.error.URLError as exc:
            raise MekoBackendError(f"Meko MCP unreachable on {method_label}: {exc.reason}") from None
        if not raw.strip():
            return {}, headers
        return self._parse_response(raw), headers

    def initialize(self) -> dict[str, Any]:
        """完成 MCP initialize + initialized 握手，缓存 Mcp-Session-Id。"""
        payload = {"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
                   "params": {"protocolVersion": self.PROTOCOL_VERSION,
                              "capabilities": {},
                              "clientInfo": {"name": "traceloom", "version": "0.2"}}}
        result, headers = self._post(payload, "initialize")
        if isinstance(result, dict) and "error" in result:
            raise MekoBackendError(f"Meko MCP error on initialize: {result['error']}")
        self.session_id = headers.get("mcp-session-id")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, "notifications/initialized")
        self._initialized = True
        return result.get("result", result) if isinstance(result, dict) else result

    def _ensure_initialized(self) -> None:
        if not self._initialized:
            self.initialize()

    def _ensure_active_conversation(self) -> str:
        """通过原始 tools/call 建立内部会话，避免与 datapack 解析相互递归。"""
        raw = self._raw_call("conversation_create", {
            "session_id": "traceloom-bootstrap", "agent_id": "meko_agent",
            "title": "TraceLoom bootstrap"})
        cid = str(raw.get("id") or raw.get("conversation_id") or "")
        if not cid:
            raise MekoBackendError("Meko Cloud conversation_create returned no id")
        self._active_conversation_id = cid
        self._conversation_owner[cid] = "meko_agent"
        return cid

    def _default_datapack_id(self) -> str:
        if self._datapack_uuid:
            return self._datapack_uuid
        if not self._active_conversation_id:
            self._ensure_active_conversation()
        packs = self._raw_call("datapack_list", {"conversation_id": self._active_conversation_id})
        rows = packs if isinstance(packs, list) else (packs.get("datapacks", []) if isinstance(packs, dict) else [])
        if not rows or not isinstance(rows[0], dict) or not rows[0].get("datapack_id"):
            raise MekoBackendError("Meko Cloud returned no datapack for this account")
        self._datapack_uuid = rows[0]["datapack_id"]
        return self._datapack_uuid

    def _normalize_args(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        args = dict(arguments)
        args.pop("scope", None)
        if name == "conversation_create":
            # 服务端为新会话使用默认 datapack；避免 _default_datapack_id 与建会话互相递归
            if "datapack_id" in args and not _UUID_RE.match(str(args["datapack_id"] or "")):
                args.pop("datapack_id")
            return args
        if name == "datapack_list":
            if not args.get("conversation_id"):
                if not self._active_conversation_id:
                    self._ensure_active_conversation()
                args["conversation_id"] = self._active_conversation_id
            return args
        if not args.get("conversation_id"):
            if not self._active_conversation_id:
                self._ensure_active_conversation()
            args["conversation_id"] = self._active_conversation_id
        if "datapack_id" in args and args["datapack_id"] and not _UUID_RE.match(str(args["datapack_id"])):
            args["datapack_id"] = self._default_datapack_id()
        if name in ("conversation_get", "conversation_add_message") and args.get("agent_id"):
            owner = self._conversation_owner.get(str(args["conversation_id"]))
            if owner and owner != args["agent_id"]:
                # 真实 3.2.4 要求 agent_id 与会话创建者一致，否则 agent_id_mismatch；
                # 四 agent 角色由 reasoning/plan/seed 与消息正文标记区分。
                args["agent_id"] = owner
        return args

    def _raw_call(self, name: str, arguments: dict[str, Any]) -> Any:
        self._ensure_initialized()
        args = self._normalize_args(name, arguments)
        payload = {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/call",
                   "params": {"name": name, "arguments": args}}
        result, _ = self._post(payload, name)
        if isinstance(result, dict) and "error" in result:
            raise MekoBackendError(f"Meko MCP error on {name}: {result['error']}")
        payload = result.get("result", result) if isinstance(result, dict) else result
        if isinstance(payload, dict) and payload.get("isError"):
            texts = " ".join(c.get("text", "") for c in payload.get("content", []) if isinstance(c, dict))
            if "free_tier_limit_reached" in texts:
                raise FreeTierLimitError("meko_cloud_free_tier")
            raise MekoBackendError(f"Meko MCP tool error on {name}: {texts[:300]}")
        content = payload.get("content", []) if isinstance(payload, dict) else []
        if content and isinstance(content[0], dict) and content[0].get("type") == "text":
            txt = content[0]["text"]
            try:
                parsed = json.loads(txt)
            except json.JSONDecodeError:
                return txt
            if isinstance(parsed, dict) and "data" in parsed and "error" not in parsed:
                return parsed["data"]
            return parsed
        return payload

    def _call(self, name: str, arguments: dict[str, Any]) -> Any:
        raw = self._raw_call(name, arguments)
        if isinstance(raw, dict) and "error" in raw:
            raise MekoBackendError(f"Meko MCP tool error on {name}: {raw['error']}")
        return raw

    @staticmethod
    def _parse_response(raw: str) -> Any:
        raw = raw.strip()
        if raw.startswith("{"):
            return json.loads(raw)
        for line in raw.splitlines():
            if line.startswith("data:"):
                candidate = line[5:].strip()
                if candidate and candidate != "[DONE]":
                    try:
                        return json.loads(candidate)
                    except json.JSONDecodeError:
                        continue
        raise MekoBackendError("Meko MCP returned an unparseable response")

    @staticmethod
    def _norm_row(row: dict[str, Any]) -> dict[str, Any]:
        text = row.get("memory") or row.get("text") or row.get("content") or ""
        score = float(row.get("score") or 0.0)
        return {"id": str(row.get("id", "")), "text": text, "score": score,
                "match_quality": match_quality(score), "metadata": row.get("metadata") or {}}

    def datapack_list(self) -> Any:
        return self._call("datapack_list", {})

    def probe(self) -> dict[str, Any]:
        """连通性探针：仅返回脱敏摘要，不返回任何凭据。"""
        init = self.initialize()
        packs = self.datapack_list()
        items = packs if isinstance(packs, list) else (packs.get("datapacks", []) if isinstance(packs, dict) else [])
        return {"endpoint": self.url, "session_established": bool(self.session_id),
                "protocol_version": self.PROTOCOL_VERSION,
                "server_info": init.get("serverInfo", {}) if isinstance(init, dict) else {},
                "datapack_count": len(items),
                "datapacks": [{"datapack_id": p.get("datapack_id"), "datapack_name": p.get("datapack_name")}
                              for p in items if isinstance(p, dict)]}

    def conversation_create(self, session_id: str, agent_id: str = "meko_agent", datapack_id: str = "default", title: str = "") -> dict[str, Any]:
        raw = self._call("conversation_create", {"session_id": session_id, "agent_id": agent_id,
                                                 "datapack_id": datapack_id, "title": title})
        cid = str(raw.get("id") or raw.get("conversation_id") or "")
        if not cid:
            raise MekoBackendError("Meko Cloud conversation_create returned no id")
        self._active_conversation_id = cid
        self._conversation_owner[cid] = agent_id
        return {"conversation_id": cid, "id": cid, "reused": False}

    def conversation_add_message(self, conversation_id: str, input: str, output: str, agent_id: str = "meko_agent",
                                 reasoning: str = "", plan: list[str] | None = None, seed: str = "") -> dict[str, Any]:
        raw = self._call("conversation_add_message", {"conversation_id": conversation_id, "input": input,
                                                      "output": output, "agent_id": agent_id,
                                                      "reasoning": reasoning, "plan": list(plan or []), "seed": seed})
        return {"message_id": str(raw.get("message_id", "")),
                "status": raw.get("status", "accepted"), "conversation_id": conversation_id}

    def conversation_get(self, conversation_id: str, agent_id: str = "meko_agent", include_messages: bool = True) -> dict[str, Any]:
        raw = self._call("conversation_get", {"conversation_id": conversation_id, "agent_id": agent_id,
                                              "include_messages": include_messages})
        if include_messages and not raw.get("messages"):
            # 真实 3.2.4 add_message 为最终一致，短轮询等待入库
            for _ in range(5):
                time.sleep(0.4)
                raw = self._call("conversation_get", {"conversation_id": conversation_id,
                                                      "agent_id": agent_id, "include_messages": True})
                if raw.get("messages"):
                    break
        for msg in raw.get("messages", []):
            if isinstance(msg, dict) and not msg.get("agent_id"):
                # 真实 3.2.4 消息不回传 agent_id；从消息自身 reasoning/plan 的角色标记还原
                blob = f"{msg.get('reasoning', '')} {json.dumps(msg.get('plan', []), ensure_ascii=False)}".lower()
                role = next((r for r in ("planner", "implementer", "reviewer", "release") if r in blob),
                            self._conversation_owner.get(str(conversation_id), agent_id))
                msg["agent_id"] = role
        return raw

    def memory_add(self, text: str, agent_id: str = "meko_agent", datapack_id: str = "default", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        args = {"text": text, "agent_id": agent_id, "datapack_id": datapack_id}
        if metadata:
            # 真实 3.2.4 metadata 可能不持久化，把关键标签并入正文保证可审计
            conv_id = metadata.get("conv_id")
            prio = metadata.get("priority")
            if conv_id and f"[{conv_id}]" not in text and f"[{conv_id}][" not in text:
                text = f"[{conv_id}]" + (f"[{prio}]" if prio else "") + " " + text
                args["text"] = text
        raw = self._call("memory_add", args)
        results = raw.get("results", []) if isinstance(raw, dict) else []
        mid = str(results[0].get("id", "")) if results else ""
        if not mid:
            raise MekoBackendError("Meko Cloud memory_add returned no memory id")
        return {"memory_id": mid, "stored": True}

    def memory_search(self, query: str, agent_id: str = "meko_agent", datapack_id: str = "default", limit: int = 10) -> list[dict[str, Any]]:
        raw = self._call("memory_search", {"query": query, "agent_id": agent_id,
                                           "datapack_id": datapack_id, "limit": limit})
        rows = raw.get("results", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        return [self._norm_row(r) for r in rows if isinstance(r, dict)][:limit]

    def context_search(self, query: str, datapack_id: str = "default", limit: int = 10, force_source: str = "auto") -> dict[str, Any]:
        raw = self._call("context_search", {"query": query, "datapack_id": datapack_id,
                                            "limit": limit, "force_source": force_source})
        results = raw.get("results", {}) if isinstance(raw, dict) else {}
        if isinstance(results, dict):
            mem = [self._norm_row(r) for r in (results.get("memory") or []) if isinstance(r, dict)][:limit]
            kb = [self._norm_row(r) for r in (results.get("knowledge_base") or []) if isinstance(r, dict)][:limit]
            conv_raw = results.get("conversation") or {}
            conv_rows = (conv_raw.get("hits") or []) if isinstance(conv_raw, dict) else (conv_raw or [])
            conv = [self._norm_row(r) for r in conv_rows if isinstance(r, dict)][:limit]
        else:
            mem, kb, conv = [], [], []
        buckets = {"memory": mem, "knowledge_base": kb, "conversation": conv}
        top = max((r["score"] for rows in buckets.values() for r in rows), default=0.0)
        return {"buckets": buckets, "best_score": top,
                "match_quality": (raw.get("match_quality") if isinstance(raw, dict) and raw.get("match_quality") else match_quality(top)),
                "agent_hint": (raw.get("agent_hint") if isinstance(raw, dict) and raw.get("agent_hint") else _hint(buckets))}

    def track_token_usage(self, conversation_id: str, name: str, input_tokens: int, output_tokens: int, model: str = "deterministic") -> dict[str, Any]:
        return self._call("track_token_usage", {"conversation_id": conversation_id, "name": name,
                                                "input_tokens": input_tokens, "output_tokens": output_tokens, "model": model})

    def knowledge_add(self, text: str, doc_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """真实两段式上传：Meko 预签名 + S3 multipart POST（仅工具链内部处理，不打印签名）。"""
        content = (text if isinstance(text, bytes) else text.encode("utf-8"))
        digest = hashlib.sha256(content).hexdigest()
        filename = f"{doc_id}.md"
        resp = self._call("knowledgebase_upload_document", {
            "filename": filename, "size": len(content), "content_hash": digest,
            "content_head_base64": base64.b64encode(content[:3072]).decode("ascii")})
        if resp.get("already_uploaded"):
            return {"document_id": doc_id, "stored": True, "already_uploaded": True}
        url, fields = resp.get("url"), resp.get("fields")
        if not url or not fields:
            raise MekoBackendError("Meko Cloud knowledgebase_upload_document returned no presigned form")
        boundary = "----TraceLoom" + uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: text/markdown\r\n\r\n'.encode("utf-8") + content + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        req = urllib.request.Request(url, data=b"".join(parts), method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                if r.status not in (200, 201, 204):
                    raise MekoBackendError(f"Meko KB S3 upload HTTP {r.status}")
        except urllib.error.HTTPError as exc:
            raise MekoBackendError(f"Meko KB S3 upload HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise MekoBackendError(f"Meko KB S3 upload unreachable: {exc.reason}") from None
        return {"document_id": doc_id, "stored": True, "already_uploaded": False}

    def artifact_put(self, filename: str, content: bytes, content_type: str = "text/plain") -> dict[str, Any]:
        raw = self._call("artifact_put", {"filename": filename,
                                          "content_base64": base64.b64encode(content).decode("ascii"),
                                          "content_type": content_type})
        return {"content_hash": str(raw.get("content_hash", "")), "filename": filename,
                "size": int(raw.get("size_bytes", len(content))),
                "already_uploaded": bool(raw.get("already_uploaded", False))}

    def artifact_get(self, content_hash: str) -> dict[str, Any]:
        raw = self._call("artifact_get", {"content_hash": content_hash})
        b64 = raw.get("content_base64", "")
        return {"content_hash": content_hash, "filename": raw.get("filename", ""),
                "size": int(raw.get("size_bytes", len(base64.b64decode(b64)) if b64 else 0)),
                "content": base64.b64decode(b64).decode("utf-8") if b64 else ""}

    def selflearning_status(self, datapack_id: str = "", last: str = "", conversation_id: str = "") -> dict[str, Any]:
        return self._call("selflearning_status", {"datapack_id": datapack_id, "last": last,
                                                  "conversation_id": conversation_id})

    def selflearning_query_log(self, band: str = "all", last: str = "7d", page: int = 1,
                               datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        return self._call("selflearning_query_log", {"band": band, "last": last, "page": page,
                                                     "datapack_id": datapack_id, "conversation_id": conversation_id})

    def selflearning_shortfalls(self, todo_id: str, datapack_id: str = "", last: str = "",
                                page: int = 1, conversation_id: str = "") -> dict[str, Any]:
        if not todo_id:
            raise MekoBackendError("selflearning_shortfalls requires todo_id")
        return self._call("selflearning_shortfalls", {"todo_id": todo_id, "datapack_id": datapack_id,
                                                      "last": last, "page": page, "conversation_id": conversation_id})

    def selflearning_verify(self, log_id: str = "", test_prompt_id: str = "",
                            datapack_id: str = "", conversation_id: str = "") -> dict[str, Any]:
        if bool(log_id) == bool(test_prompt_id):
            raise MekoBackendError("selflearning_verify requires exactly one of log_id or test_prompt_id")
        return self._call("selflearning_verify", {"log_id": log_id, "test_prompt_id": test_prompt_id,
                                                  "datapack_id": datapack_id, "conversation_id": conversation_id})


def make_backend(name: str = "local", **kwargs: Any) -> MekoBackend:
    if name == "local":
        return LocalBackend(**kwargs)
    if name == "meko-cloud":
        return MekoCloudBackend(**kwargs)
    raise MekoBackendError(f"unknown backend: {name}")

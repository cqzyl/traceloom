"""TraceLoom · 确定性依赖图与爆炸半径引擎（复用 BlastRadius 算法思想，零外部依赖）。"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any

MAX_DEPTH = 3
RISK_THRESHOLDS = {"BLOCK": 0.75, "CAUTION": 0.40}


def _round(value: float) -> float:
    return round(value, 6)


def load_graph(project: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """构建 from -> [(to, weight, symbol)] 邻接表。"""
    graph: dict[str, dict[str, Any]] = {}
    for node in project.get("nodes", []):
        graph.setdefault(node["id"], {"meta": node, "out": [], "in": []})
    for edge in project.get("edges", []):
        src, dst = edge["from"], edge["to"]
        graph.setdefault(src, {"meta": {"id": src}, "out": [], "in": []})
        graph.setdefault(dst, {"meta": {"id": dst}, "out": [], "in": []})
        record = {"to": dst, "weight": float(edge.get("weight", 1.0)), "symbol": edge.get("symbol", "")}
        graph[src]["out"].append(record)
        graph[dst]["in"].append({"from": src, "weight": record["weight"], "symbol": record["symbol"]})
    return graph


def blast_radius(project: dict[str, Any], change_files: list[str], change_symbol: str = "") -> dict[str, Any]:
    """从改动节点正向遍历，按边权衰减累计影响分并输出风险等级与建议门禁。"""
    graph = load_graph(project)
    roots = [f for f in sorted(set(change_files)) if f in graph]
    if not roots:
        return {"roots": sorted(set(change_files)), "affected": [], "score": 0.0,
                "risk": "GO", "gate": "AUTO", "sha256": hashlib.sha256(b"empty").hexdigest()}

    best: dict[str, float] = {root: 0.0 for root in roots}
    parents: dict[str, str] = {}
    queue: deque[tuple[str, int, float]] = deque()
    for root in roots:
        queue.append((root, 0, 1.0))

    while queue:
        node, depth, impact = queue.popleft()
        if depth >= MAX_DEPTH:
            continue
        for edge in graph[node]["out"]:
            nxt = edge["to"]
            # 符号级改动只沿匹配符号或通用边传播；根节点不计为受影响下游
            if nxt in best or (change_symbol and edge["symbol"] and edge["symbol"] != change_symbol):
                continue
            candidate = _round(impact * edge["weight"] * 0.90)
            if candidate > best.get(nxt, 0.0) and candidate > 0.01:
                best[nxt] = candidate
                parents[nxt] = node
                queue.append((nxt, depth + 1, candidate))

    score = _round(max(best.values(), default=0.0))
    risk = "BLOCK" if score >= RISK_THRESHOLDS["BLOCK"] else ("CAUTION" if score >= RISK_THRESHOLDS["CAUTION"] else "GO")
    gate = {"BLOCK": "REVIEWER + RELEASE SIGN-OFF", "CAUTION": "REVIEWER", "GO": "AUTO"}[risk]
    affected = [{"node": n, "impact": s, "via": parents.get(n, "root"),
                 "tier": graph[n]["meta"].get("tier", "unknown")}
                for n, s in sorted(best.items(), key=lambda kv: (-kv[1], kv[0])) if s > 0]
    result = {"roots": roots, "changed_symbol": change_symbol, "affected": affected,
              "score": score, "risk": risk, "gate": gate}
    result["sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return result


def conventions_hit(conventions: list[dict[str, Any]], blast: dict[str, Any]) -> list[dict[str, Any]]:
    """返回被本次爆炸半径命中的 P0/P1 约定（按 tags / applies_to / node 匹配）。"""
    nodes = {a["node"] for a in blast["affected"]}
    hits = []
    for c in conventions:
        tags = set(c.get("tags", []))
        applies = set(c.get("applies_to", []))
        if (nodes & applies) or (blast["risk"].lower() in tags):
            hits.append(c)
    return sorted(hits, key=lambda c: (c.get("priority", "P2"), c["id"]))


def quality_score(blast: dict[str, Any], hit_conventions: list[dict[str, Any]], expected_risk: str) -> dict[str, Any]:
    """确定性答案质量评分（0~100）：按风险等级做对应红线检查 + 风险等级一致 + 证据/影响清单齐全。"""
    p0_hits = [c for c in hit_conventions if c.get("priority") == "P0"]
    if blast["risk"] == "GO":
        redline_ok = not p0_hits  # 低风险改动应确认未触发 P0 红线
        evidence_ok = bool(hit_conventions) or bool(blast["affected"]) or blast["risk"] == "GO"
    else:
        redline_ok = bool(p0_hits)
        evidence_ok = bool(hit_conventions)
    checks = {
        "redline_checked": redline_ok,
        "risk_correct": blast["risk"] == expected_risk,
        "evidence_attached": evidence_ok,
    }
    score = 40 * checks["redline_checked"] + 40 * checks["risk_correct"] + 20 * checks["evidence_attached"]
    return {"score": score, "checks": checks}

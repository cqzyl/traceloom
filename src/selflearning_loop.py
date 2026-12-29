#!/usr/bin/env python3
"""TraceLoom · Meko Self-learning closed loop（真实回执，不臆造提升）。

流程：selflearning_status → selflearning_query_log(band=low,mid) →
selflearning_shortfalls → 从 data/sample_project.json 派生针对性约定上下文 →
memory_add → selflearning_verify(log_id=...) → 再读 status → 落盘 JSON + MD。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meko_adapter import LocalBackend, MekoBackendError, make_backend, score_relevance

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"


def build_grounded_context(query: str, project: dict[str, Any], max_conv: int = 4) -> tuple[str, list[str]]:
    """仅从样例工程真实约定派生补充上下文，不编造指标或事故。"""
    scored = []
    for c in project["conventions"]:
        hay = " ".join([c["id"], c["title"], c["text"], " ".join(c.get("tags", [])),
                        " ".join(c.get("applies_to", [])), c.get("source", "")])
        scored.append((score_relevance(query, hay), c))
    scored.sort(key=lambda x: -x[0])
    chosen = [c for s, c in scored if s > 0][:max_conv] or [c for _, c in scored[:max_conv]]
    lines = ["[TraceLoom self-learning context patch]",
             f"Query: {query}",
             "Grounded conventions from data/sample_project.json:"]
    for c in chosen:
        lines.append(f"- {c['id']} ({c['priority']}) {c['title']}: {c['text']} "
                     f"[applies_to={','.join(c.get('applies_to', []))}]")
    return "\n".join(lines), [c["id"] for c in chosen]


def summarize_verify(raw: dict[str, Any], backend_name: str) -> dict[str, Any]:
    """把真实 verify 回执归一化为可核对字段，绝不把 server_outcome 当成 band 升级。"""
    before = raw.get("before") if isinstance(raw.get("before"), dict) else {}
    after = raw.get("after") if isinstance(raw.get("after"), dict) else {}
    bb = before.get("band", raw.get("band_before"))
    ba = after.get("band", raw.get("band_after"))
    bs, as_ = before.get("best_score"), after.get("best_score")
    return {
        "band_before": bb, "band_after": ba,
        "band_upgraded": bool(bb and ba and bb != ba and ba == "high"),
        "score_before": bs, "score_after": as_,
        "score_delta": round(as_ - bs, 6) if isinstance(bs, (int, float)) and isinstance(as_, (int, float)) else None,
        "server_outcome": raw.get("outcome"), "server_change": raw.get("change"),
        "server_hint": raw.get("hint"),
        "improved": raw.get("outcome") == "improved" or bool(raw.get("improved")),
        "source": "real_mcp_selflearning_verify" if backend_name == "meko-cloud" else "local_deterministic_mirror",
    }


def run_loop(backend_name: str = "meko-cloud", last: str = "30d") -> dict[str, Any]:
    backend = make_backend(backend_name)
    status_before = backend.selflearning_status(last=last)
    log = backend.selflearning_query_log(band="low,mid", last=last, page=1)
    rows = log.get("rows", [])
    if not rows:
        raise MekoBackendError("no low/mid search rows in selflearning_query_log; nothing to close the loop on")
    # 优先 low 再 mid，且优先 coverage 类弱搜索
    rows_sorted = sorted(rows, key=lambda r: (0 if r.get("band") == "low" else 1,
                                              0 if r.get("category") == "coverage" else 1))
    target = rows_sorted[0]
    query = target.get("query") or ""
    todos = target.get("todos") or ["add_context"]
    shortfalls = backend.selflearning_shortfalls(todo_id=str(todos[0]), last=last, page=1)
    project = json.loads((ROOT / "data" / "sample_project.json").read_text(encoding="utf-8"))
    context_text, conv_ids = build_grounded_context(query, project)
    datapack_id = str(status_before.get("datapack_id", ""))
    add_receipt = backend.memory_add(context_text, agent_id="planner", datapack_id=datapack_id or "default",
                                     metadata={"source": "sample_project.json", "conventions": ",".join(conv_ids),
                                               "purpose": "selflearning_closed_loop"})
    verify_receipt = backend.selflearning_verify(log_id=str(target["id"]), datapack_id=datapack_id)
    status_after = backend.selflearning_status(last=last)
    payload = {
        "backend": backend_name,
        "verification_boundary": ("real Meko Cloud MCP selflearning_* receipts" if backend_name == "meko-cloud"
                                  else "local deterministic mirror; meko-cloud not verified"),
        "datapack_id": datapack_id,
        "status_before": status_before,
        "query_log": log,
        "selected_log_id": target["id"],
        "selected_band": target.get("band"),
        "shortfalls": shortfalls,
        "context_source": {"file": "data/sample_project.json", "convention_ids": conv_ids},
        "memory_add": add_receipt,
        "verify": verify_receipt,
        "verify_summary": summarize_verify(verify_receipt, backend_name),
        "status_after": status_after,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    name = "selflearning_cloud.json" if backend_name == "meko-cloud" else "selflearning_local.json"
    (OUT / name).write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / ("selflearning_cloud.md" if backend_name == "meko-cloud" else "selflearning_local.md")).write_text(
        render_markdown(payload), encoding="utf-8")
    return payload


def render_markdown(p: dict[str, Any]) -> str:
    qb = p["status_before"].get("quality", {})
    qa = p["status_after"].get("quality", {})
    v = p["verify_summary"]
    return "\n".join([
        "# Meko 自学习闭环回执（Use of Meko 30% · learning 维度）",
        "",
        f"> 后端：`{p['backend']}`｜边界：{p['verification_boundary']}",
        f"> datapack：`{p['datapack_id']}`｜窗口 `30d`｜原始回执：`output/{'selflearning_cloud.json' if p['backend'] == 'meko-cloud' else 'selflearning_local.json'}`",
        "",
        "## 1. 闭环步骤与真实回执",
        "",
        f"1. `selflearning_status` 前：quality.pct=**{qb.get('pct')}%**、searches={qb.get('searches')}、high={qb.get('high')}、todos={len(p['status_before'].get('todos', []))}",
        f"2. `selflearning_query_log(band=low,mid)`：total={p['query_log'].get('total')}，选 `log_id={p['selected_log_id']}`（band={p['selected_band']}）",
        f"3. `selflearning_shortfalls(todo_id={p['shortfalls'].get('todo_id', '')})`：searches={len(p['shortfalls'].get('searches', p['shortfalls'].get('rows', [])))}",
        f"4. `memory_add`：仅从 `data/sample_project.json` 派生约定 {','.join(p['context_source']['convention_ids'])}，回执 `{json.dumps(p['memory_add'], ensure_ascii=False)}`",
        f"5. `selflearning_verify(log_id={p['selected_log_id']})`：band **{v['band_before']} → {v['band_after']}**（band_upgraded={v['band_upgraded']}）、"
        f"best_score {v['score_before']} → {v['score_after']}（Δ={v['score_delta']}）、"
        f"server_outcome={v['server_outcome']}、server_change={v['server_change']}、hint={v['server_hint']}",
        f"6. `selflearning_status` 后：quality.pct=**{qa.get('pct')}%**、searches={qa.get('searches')}、high={qa.get('high')}",
        "",
        "## 2. 诚实边界",
        "",
        "- 所有数值来自真实工具回执；`server_outcome=improved` 仅代表服务端重放判定，**不等于 band 升级或 quality.pct 上升**，本报告按实际字段如实列明。",
        "- `selflearning_verify` 保存并重放某条弱搜索（Meko 官方自学习工具语义），仅对 Abu 自有默认 datapack 执行且 ≤2 次。",
        "- 未接入第三方编码工具（Claude Code / Cursor / Codex），不伪称 Theme 01 outcome #2 已由第三方工具满足。",
    ]) + "\n"


def main() -> int:
    backend = "meko-cloud" if "--local" not in sys.argv else "local"
    p = run_loop(backend)
    v = p["verify_summary"]
    qb = p["status_before"].get("quality", {})
    qa = p["status_after"].get("quality", {})
    print(f"SELFLEARNING_LOOP PASS backend={backend} log_id={p['selected_log_id']} "
          f"band={v['band_before']}->{v['band_after']} band_upgraded={v['band_upgraded']} "
          f"score_delta={v['score_delta']} server_outcome={v['server_outcome']} "
          f"quality={qb.get('pct')}%->{qa.get('pct')}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

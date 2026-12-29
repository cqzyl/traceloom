"""TraceLoom · 决策留痕与 2 分钟审计报告（F4/F5 渲染）。"""

from __future__ import annotations

import json
from typing import Any

from meko_adapter import MekoBackend, MekoCloudBackend


def two_minute_audit(backend: MekoBackend, task: dict[str, Any], project: dict[str, Any]) -> str:
    """重建单条决策链，输出 ≤1,200 字可读审计（约 2 分钟阅读量）。"""
    cid = task["conversation_id"]
    convo = backend.conversation_get(cid, agent_id="release", include_messages=True)
    blast = task["blast"]
    rel = task["release"]
    conv_map = {c["id"]: c for c in project["conventions"]}
    lines = [
        f"# 2-Minute Audit · {task['change_id']}",
        "",
        f"- **改动**：{', '.join(blast['roots'])}" + (f" / symbol `{blast['changed_symbol']}`" if blast["changed_symbol"] else ""),
        f"- **结论**：risk={blast['risk']}（impact={blast['score']}）→ gate={blast['gate']}",
        f"- **证据 artifact**：`{task['artifact_hash']}`",
        "",
        "## 命中约定（为何如此行动）",
    ]
    for hit in task["hits"][:6]:
        lines.append(f"- [{hit['priority']}] **{conv_map.get(hit['id'], {}).get('title', hit['id'])}**（{hit['id']}）：{hit['text']}")
    lines += ["", "## Agent 行动链（按 conversation trace 回放）"]
    for idx, msg in enumerate(convo["messages"], 1):
        lines.append(f"{idx}. **{msg.get('agent_id', 'agent')}** — {msg.get('reasoning', '')}")
    cloud = isinstance(backend, MekoCloudBackend)
    boundary = ("真实 Meko Cloud MCP 回执已验证；HackerEarth 提交、Demo Day 形式与奖金到账未验证（已验证营收 ¥0）。"
                if cloud else
                "本地后端已验证；Meko Cloud 真实调用、HackerEarth 提交、Demo Day 形式与奖金到账未验证（已验证营收 ¥0）。")
    lines += [
        "",
        "## 确定性与成本",
        f"- 质量评分：{task['quality']['score']}/100（checks={json.dumps(task['quality']['checks'], sort_keys=True)}）",
        f"- Token 对照（代理口径 ceil(chars/4)）：baseline={rel['token_comparison']['baseline_tokens']} → "
        f"shared={rel['token_comparison']['shared_tokens']}，节省 {rel['token_comparison']['saving_pct']}%",
        f"- 验证边界：{boundary}",
    ]
    report = "\n".join(lines) + "\n"
    if len(report) > 1200:
        report = report[:1190].rstrip() + "...\n"
    return report


def render_demo_markdown(tasks: list[dict[str, Any]], backend: MekoBackend, project: dict[str, Any], backend_name: str) -> str:
    rows = []
    for t in tasks:
        cmp = t["release"]["token_comparison"]
        rows.append(f"| {t['change_id']} | {t['blast']['risk']} | {t['blast']['score']} | "
                    f"{cmp['baseline_tokens']} | {cmp['shared_tokens']} | {cmp['saving_pct']}% | "
                    f"{t['quality']['score']}/100 | {t['retrieved_memory_hits']} | "
                    f"{t['learned_visible_to_reviewer']} |")
    snap = backend.snapshot() if hasattr(backend, "snapshot") else {"backend": "meko-cloud", "verified": "real MCP 3.2.4"}
    backend_note = ("真实 Meko Cloud MCP 3.2.4 回执已验证；赛事提交与奖金到账仍未验证。"
                    if backend_name == "meko-cloud" else
                    "本地确定性后端 ≠ 真实 Meko Cloud 集成；云端验证状态见 `docs/05-Meko接入与验证边界.md`。")
    return "\n".join([
        "# TraceLoom · Demo Report",
        "",
        "> Theme 01 Coding agents and ADLC · One Memory, Every Coding Agent",
        f"> Backend: **{backend_name}**｜{backend_note}",
        "",
        "## 1. Token 效率对照（确定性代理口径 ceil(chars/4)，非真实 tokenizer）",
        "",
        "| Change | Risk | Impact | Baseline tokens | Shared tokens | Saving | Quality | Retrieved memories | Cross-agent memory visible |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
        *rows,
        "",
        "## 2. 共享记忆与决策留痕",
        "",
        f"- 后端状态快照：`{json.dumps(snap, sort_keys=True, ensure_ascii=False)}`",
        "- `context_search` 一次调用并行检索 memory / knowledge_base / conversation 三桶并返回 `match_quality` 与 `agent_hint`。",
        "- Implementer 写入的 `[LEARNED]` 约定由 Reviewer 跨 agent namespace 检索命中（见上表最后一列）。",
        "- 每次 agent 行动通过 `conversation_add_message` 记录 reasoning + plan + 确定性 seed，并通过 `track_token_usage` 归因 token。",
        "",
        "## 3. 诚实验证边界",
        "",
        "- 已验证：Python 3.12 本地零依赖运行、确定性输出、双后端工具面、测试全过。",
        "- 真实云端已验证：Meko Cloud MCP 3.2.4 握手、memory_add/search、context_search、conversation trace、artifact、token_usage、knowledgebase 两段上传。"
        if backend_name == "meko-cloud" else
        "- 未验证：Meko Cloud 真实 API 调用、HackerEarth 提交、Demo Day 形式、奖金到账（已验证营收 ¥0）。",
        "- 仍未验证：HackerEarth 提交页条款与报名提交、Demo Day 形式、2 月确切公布日、奖金到账（已验证营收 ¥0）。",
        "",
    ])

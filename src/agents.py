"""TraceLoom · 四编码 agent 共享上下文协作（F2/F3/F5）。"""

from __future__ import annotations

import json
import math
from typing import Any

from blast_engine import blast_radius, conventions_hit, quality_score
from meko_adapter import MekoBackend


def estimate_tokens(text: str) -> int:
    """确定性代理口径：ceil(chars/4)，非真实 tokenizer 实测（README 明示）。"""
    return math.ceil(len(text) / 4)


def _conversation(backend: MekoBackend, session_id: str, agent_id: str, title: str) -> str:
    return backend.conversation_create(session_id=session_id, agent_id=agent_id,
                                       datapack_id="traceloom-datapack", title=title)["conversation_id"]


def _say(backend: MekoBackend, cid: str, agent_id: str, inp: str, out: str,
         reasoning: str, plan: list[str], seed: str) -> str:
    return backend.conversation_add_message(
        conversation_id=cid, input=inp, output=out, agent_id=agent_id,
        reasoning=reasoning, plan=plan, seed=seed)["message_id"]


def run_collaborative_task(backend: MekoBackend, project: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """四 agent 顺序协作：Planner -> Implementer -> Reviewer -> Release。"""
    cid = _conversation(backend, f"session-{change['change_id']}", "planner",
                        f"TraceLoom {change['change_id']}")
    conventions = project["conventions"]
    blast = blast_radius(project, change["files"], change.get("symbol", ""))
    hits = conventions_hit(conventions, blast)
    # 检索词由改动本身 + 通用工程约束语义派生，不夹带命中约定答案
    query = (f"{change['change_id']} {' '.join(change['files'])} {change.get('symbol', '')} "
             f"红线 约定 安全 门禁 审查 发布 凭据 外来库 release safety conventions")

    # Planner：检索共享约定，形成任务计划
    p_search = backend.context_search(query, datapack_id="traceloom-datapack", limit=3, force_source="auto")
    p_plan = [f"Check conventions for {change['change_id']}", "Compute blast radius", "Attach decision trace"]
    _say(backend, cid, "planner", query, "plan_ready",
         f"Planner retrieved {sum(len(v) for v in p_search['buckets'].values())} shared context hits; "
         f"match_quality={p_search['match_quality']}.", p_plan, f"{change['change_id']}|planner")
    backend.track_token_usage(cid, "planner", estimate_tokens(query), 32)

    # Implementer：检索命中约定 + 新增一条仅由本 agent 写入的约定，供后续 agent 共享验证
    i_search = backend.context_search(query, datapack_id="traceloom-datapack", limit=3, force_source="memory")
    learned = (f"[LEARNED][P1][共享记忆验证] {change['change_id']} 改动 {','.join(change['files'])} "
               f"命中 {len(hits)} 条项目约定，需保留 decision trace 与证据 ID。")
    learned_res = backend.memory_add(learned, agent_id="implementer", datapack_id="traceloom-datapack",
                                     metadata={"priority": "P1", "conv_id": "LEARNED", "tags": ["shared", "trace"]})
    provenance_query = f"{change['change_id']} 共享记忆验证 decision trace 证据 ID"
    shared_hit = backend.memory_search(provenance_query, agent_id="reviewer",
                                       datapack_id="traceloom-datapack", limit=5)
    learned_visible_to_reviewer = any(r["id"] == learned_res["memory_id"] for r in shared_hit)
    _say(backend, cid, "implementer", query, "change_proposal_ready",
         f"Implementer reused {len(i_search['buckets']['memory'])} shared memories and wrote one learned convention.",
         ["reuse_shared_context", "record_learned_convention"], f"{change['change_id']}|implementer")
    backend.track_token_usage(cid, "implementer",
                              estimate_tokens(query + json.dumps(i_search["buckets"]["memory"], ensure_ascii=False)), 64)

    # Reviewer：爆炸半径 + 红线命中 + 确定性质量评分 + artifact 留痕
    # 与 baseline 使用相同正文格式（只含命中约定正文），避免 JSON 元数据膨胀造成的假对照
    shared_context = "\n".join(
        f"[{r['metadata'].get('conv_id', r['id'])}][{r['metadata'].get('priority', '')}] {r['text']}"
        for r in i_search["buckets"]["memory"])
    shared_tokens = estimate_tokens(query + shared_context)
    baseline_context = "\n".join(f"[{c['id']}][{c['priority']}] {c['title']} {c['text']}" for c in conventions)
    baseline_tokens = estimate_tokens(query + baseline_context)
    q = quality_score(blast, hits, change["expected_risk"])
    review_output = json.dumps({"risk": blast["risk"], "score": blast["score"],
                                "gate": blast["gate"], "quality": q}, sort_keys=True, ensure_ascii=False)
    artifact = backend.artifact_put(f"review-{change['change_id']}.json", review_output.encode("utf-8"))
    _say(backend, cid, "reviewer", shared_context or query, review_output,
         f"Reviewer hit {len(hits)} conventions including "
         f"{sum(1 for c in hits if c['priority'] == 'P0')} P0 redlines; risk={blast['risk']}, gate={blast['gate']}.",
         ["compute_blast_radius", "apply_redlines", "store_artifact"], f"{change['change_id']}|reviewer")
    backend.track_token_usage(cid, "reviewer", shared_tokens, estimate_tokens(review_output))

    # Release：回放 conversation + artifact，输出发布门禁建议
    convo = backend.conversation_get(cid, agent_id="release", include_messages=True)
    art = backend.artifact_get(artifact["content_hash"])
    release_decision = {"change_id": change["change_id"], "risk": blast["risk"],
                        "gate": blast["gate"], "artifact_hash": artifact["content_hash"],
                        "turns": len(convo["messages"]), "artifact_bytes": art["size"],
                        "token_comparison": {"baseline_tokens": baseline_tokens,
                                             "shared_tokens": shared_tokens,
                                             "saved_tokens": baseline_tokens - shared_tokens,
                                             "saving_pct": round(100 * (baseline_tokens - shared_tokens) / max(1, baseline_tokens), 2)},
                        "quality": q}
    _say(backend, cid, "release", art["content"], json.dumps(release_decision, sort_keys=True, ensure_ascii=False),
         f"Release replayed {len(convo['messages'])} turns and artifact {artifact['content_hash'][:12]}.",
         ["replay_trace", "emit_release_gate"], f"{change['change_id']}|release")
    backend.track_token_usage(cid, "release", estimate_tokens(art["content"]),
                              estimate_tokens(json.dumps(release_decision, ensure_ascii=False)))

    return {"change_id": change["change_id"], "conversation_id": cid, "blast": blast,
            "hits": hits, "quality": q, "release": release_decision,
            "learned_memory_id": learned_res["memory_id"],
            "learned_visible_to_reviewer": learned_visible_to_reviewer,
            "retrieved_memory_hits": len(i_search["buckets"]["memory"]),
            "artifact_hash": artifact["content_hash"],
            "context_search": p_search}

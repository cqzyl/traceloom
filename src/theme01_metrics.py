"""Theme 01 before/after metrics computed strictly from real demo receipts.

No synthetic numbers, no claim of real tokenizer or real violation counts.
All values are deterministic proxies derived from data/sample_project.json and
output/demo_cloud.json (or output/demo.json for local backend).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
AGENT_ROLES = ("planner", "implementer", "reviewer", "release")


def load_metrics(cloud: bool = True) -> dict[str, Any]:
    project = json.loads((ROOT / "data" / "sample_project.json").read_text(encoding="utf-8"))
    receipt_name = "demo_cloud.json" if cloud else "demo.json"
    receipt_path = ROOT / "output" / receipt_name
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))

    conventions = project["conventions"]
    total_conv = len(conventions)
    p0_conv = sum(1 for c in conventions if c.get("priority") == "P0")
    # Before: each agent starting from zero must be handed the entire convention set.
    # After: conventions are codified once into one Meko datapack.
    baseline_injections = len(AGENT_ROLES) * total_conv
    shared_injections = total_conv

    rows = []
    for t in receipt["tasks"]:
        cmp = t["release"]["token_comparison"]
        hits = t["hits"]
        rows.append({
            "change_id": t["change_id"],
            "risk": t["blast"]["risk"],
            "gate": t["blast"]["gate"],
            "baseline_tokens": cmp["baseline_tokens"],
            "shared_tokens": cmp["shared_tokens"],
            "saving_pct": cmp["saving_pct"],
            "p0_hits_before": 0,
            "p0_hits_after": sum(1 for h in hits if h.get("priority") == "P0"),
            "convention_hits_after": len(hits),
            "quality_after": t["quality"]["score"],
            "retrieved_memory_hits": t.get("retrieved_memory_hits", 0),
            "cross_agent_visible": t.get("learned_visible_to_reviewer", False),
        })

    return {
        "source_receipt": receipt_name,
        "backend": receipt["backend"],
        "verification_boundary": receipt["verification_boundary"],
        "agent_roles": list(AGENT_ROLES),
        "conventions_total": total_conv,
        "conventions_p0": p0_conv,
        "baseline_convention_injections": baseline_injections,
        "shared_convention_injections": shared_injections,
        "injection_saving_pct": round(100.0 * (1 - shared_injections / baseline_injections), 2),
        "tasks": rows,
    }


def render_markdown(m: dict[str, Any]) -> str:
    lines = [
        "# Theme 01 · Before vs After 度量（确定性代理口径）",
        "",
        f"> 数据源：`output/{m['source_receipt']}`（backend=`{m['backend']}`，{m['verification_boundary']}）",
        "> 口径声明：token 为 `ceil(chars/4)` 代理值，非真实 tokenizer；P0 红线覆盖为「无共享 datapack → 0 条检索命中」与「Meko 共享记忆 → 真实命中」的对照，非真实生产违规事故统计；重复灌输次数按 4 角色 × 12 条约定确定性计算。",
        "",
        "## 1. 重复约定灌输（repeated prompts 代理）",
        "",
        "| 指标 | Before（无 Meko 共享 datapack） | After（Meko 单一 datapack） | 下降 |",
        "|---|---:|---:|---:|",
        f"| 约定灌输次数（{len(m['agent_roles'])} agents × {m['conventions_total']} 条约定） | {m['baseline_convention_injections']} | {m['shared_convention_injections']} | {m['injection_saving_pct']}% |",
        "",
        "## 2. 逐变更对照（真实 MCP 回执派生）",
        "",
        "| Change | Risk | Baseline tokens | Shared tokens | Token saving | P0 红线覆盖 Before→After | 命中约定数 | Quality | 跨 agent 记忆可见 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in m["tasks"]:
        lines.append(
            f"| {r['change_id']} | {r['risk']} | {r['baseline_tokens']} | {r['shared_tokens']} | "
            f"{r['saving_pct']}% | {r['p0_hits_before']}→{r['p0_hits_after']} | "
            f"{r['convention_hits_after']} | {r['quality_after']}/100 | {r['cross_agent_visible']} |"
        )
    lines += [
        "",
        "## 3. 未验证/不可主张",
        "",
        "- 未接入第三方真实编码工具（Claude Code / Cursor / Codex），故「≥2 个不同编码 agent 产出一致代码」仅以 4 个自研确定性角色 + 官方 `meko agent connect` 配置模板覆盖，见 `docs/07-多工具连接与主题01对齐.md`。",
        "- 未测量真实生产违规数、真实 LLM tokenizer 计数、真机延迟与费用；无奖金到账（已验证营收 ¥0）。",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    import sys
    cloud = "--local" not in sys.argv
    m = load_metrics(cloud=cloud)
    md = render_markdown(m)
    out = ROOT / "output" / ("theme01_metrics_cloud.md" if cloud else "theme01_metrics_local.md")
    out.write_text(md, encoding="utf-8")
    print(f"THEME01_METRICS PASS source={m['source_receipt']} injections={m['baseline_convention_injections']}->{m['shared_convention_injections']} ({m['injection_saving_pct']}%) tasks={len(m['tasks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

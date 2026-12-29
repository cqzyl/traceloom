#!/usr/bin/env python3
"""TraceLoom CLI · selftest / demo（Python 3.12 标准库，零第三方依赖）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents import run_collaborative_task
from conventions import codify, load_sample
from meko_adapter import LocalBackend, MekoBackendError, make_backend, score_relevance
from trace import render_demo_markdown, two_minute_audit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"


def run_demo(backend_name: str = "local") -> dict[str, object]:
    project = load_sample()
    backend = make_backend(backend_name)
    codify(backend, project, agent_id="planner")
    tasks = [run_collaborative_task(backend, project, ch) for ch in project["changes"]]
    audits = {t["change_id"]: two_minute_audit(backend, t, project) for t in tasks}
    report_md = render_demo_markdown(tasks, backend, project, backend_name)
    payload = {"project_id": project["project_id"], "backend": backend_name,
               "tasks": tasks, "audits": audits,
               "snapshot": backend.snapshot() if hasattr(backend, "snapshot") else {"backend": "meko-cloud"},
               "verification_boundary": ("real Meko Cloud MCP receipts" if backend_name == "meko-cloud"
                                         else "local backend verified; meko-cloud integration not verified")}

    OUT.mkdir(parents=True, exist_ok=True)
    out_name = "demo_cloud.json" if backend_name == "meko-cloud" else "demo.json"
    (OUT / out_name).write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "demo.md").write_text(report_md, encoding="utf-8")
    for cid, text in audits.items():
        (OUT / f"audit_{cid}.md").write_text(text, encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="TraceLoom / ContextCon Theme 01")
    parser.add_argument("command", choices=["selftest", "demo", "probe", "learning"])
    parser.add_argument("--backend", choices=["local", "meko-cloud"], default="local")
    args = parser.parse_args()
    if args.command == "selftest":
        sys.path.insert(0, str(ROOT / "tests"))
        import test_all
        return 0 if test_all.run_all() else 1
    try:
        if args.command == "probe":
            backend = make_backend("meko-cloud")
            print(json.dumps(backend.probe(), indent=2, ensure_ascii=False))
            return 0
        if args.command == "learning":
            from selflearning_loop import run_loop
            p = run_loop(args.backend)
            v = p["verify_summary"]
            print(f"SELFLEARNING_LOOP PASS backend={args.backend} log_id={p['selected_log_id']} "
                  f"band={v['band_before']}->{v['band_after']} band_upgraded={v['band_upgraded']} "
                  f"score_delta={v['score_delta']} server_outcome={v['server_outcome']} "
                  f"quality={p['status_before'].get('quality', {}).get('pct')}%->"
                  f"{p['status_after'].get('quality', {}).get('pct')}%")
            return 0
        payload = run_demo(args.backend)
    except MekoBackendError as exc:
        print(f"BACKEND_ERROR: {exc}", file=sys.stderr)
        return 2
    for t in payload["tasks"]:
        cmp = t["release"]["token_comparison"]
        print(f"DEMO_PASS change={t['change_id']} risk={t['blast']['risk']} "
              f"quality={t['quality']['score']} baseline={cmp['baseline_tokens']} "
              f"shared={cmp['shared_tokens']} saved={cmp['saving_pct']}% "
              f"cross_agent={t['learned_visible_to_reviewer']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""TraceLoom · 约定 codify 与样例工程载入（F1）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from meko_adapter import MekoBackend

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "data" / "sample_project.json"
DATAPACK_ID = "traceloom-datapack"


def load_sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def codify(backend: MekoBackend, project: dict[str, Any], agent_id: str = "planner") -> list[str]:
    """把约定与决策规则写入共享 datapack；返回 memory_id 列表。"""
    ids = []
    for conv in project["conventions"]:
        text = f"[{conv['id']}][{conv['priority']}][{conv['title']}] {conv['text']} (source: {conv['source']})"
        res = backend.memory_add(text, agent_id=agent_id, datapack_id=DATAPACK_ID,
                                 metadata={"priority": conv["priority"], "conv_id": conv["id"],
                                           "tags": conv["tags"], "source": conv["source"]})
        ids.append(res["memory_id"])
    digest_text = json.dumps(project["conventions"], sort_keys=True, ensure_ascii=False)
    backend.knowledge_add(digest_text, doc_id="kb_conventions_v1",
                          metadata={"title": "Project conventions digest", "count": len(project["conventions"]),
                                    "datapack_id": DATAPACK_ID})
    return ids

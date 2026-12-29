# Meko 自学习闭环回执（Use of Meko 30% · learning 维度）

> 后端：`meko-cloud`｜边界：real Meko Cloud MCP selflearning_* receipts
> datapack：`de2cd024-3ff7-4766-ba5d-9cbce02dffb5`｜窗口 `30d`｜原始回执：`output/selflearning_cloud.json`

## 1. 闭环步骤与真实回执

1. `selflearning_status` 前：quality.pct=**9%**、searches=11、high=1、todos=4
2. `selflearning_query_log(band=low,mid)`：total=10，选 `log_id=750dfae7-5fac-45f0-9c17-c68b51d905ab`（band=mid）
3. `selflearning_shortfalls(todo_id=)`：searches=2
4. `memory_add`：仅从 `data/sample_project.json` 派生约定 CONV-06,CONV-10,CONV-02,CONV-03，回执 `{"memory_id": "fd0f0a65-ab90-4e63-84b6-28f0814573b3", "stored": true}`
5. `selflearning_verify(log_id=750dfae7-5fac-45f0-9c17-c68b51d905ab)`：band **mid → mid**（band_upgraded=False）、best_score 0.697 → 0.6969（Δ=-0.0001）、server_outcome=worse、server_change=-0.0001、hint=The result got weaker than before. Compare before and after, and see added_since_last_run for what changed.
6. `selflearning_status` 后：quality.pct=**9%**、searches=11、high=1

## 2. 诚实边界

- 所有数值来自真实工具回执；`server_outcome=improved` 仅代表服务端重放判定，**不等于 band 升级或 quality.pct 上升**，本报告按实际字段如实列明。
- `selflearning_verify` 保存并重放某条弱搜索（Meko 官方自学习工具语义），仅对 Abu 自有默认 datapack 执行且 ≤2 次。
- 未接入第三方编码工具（Claude Code / Cursor / Codex），不伪称 Theme 01 outcome #2 已由第三方工具满足。

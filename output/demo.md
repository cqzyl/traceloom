# TraceLoom · Demo Report

> Theme 01 Coding agents and ADLC · One Memory, Every Coding Agent
> Backend: **local**｜本地确定性后端 ≠ 真实 Meko Cloud 集成；云端验证状态见 `docs/05-Meko接入与验证边界.md`。

## 1. Token 效率对照（确定性代理口径 ceil(chars/4)，非真实 tokenizer）

| Change | Risk | Impact | Baseline tokens | Shared tokens | Saving | Quality | Retrieved memories | Cross-agent memory visible |
|---|---|---:|---:|---:|---:|---:|---:|---|
| CHG-01 | BLOCK | 0.855 | 248 | 117 | 52.82% | 100/100 | 3 | True |
| CHG-02 | GO | 0.0 | 245 | 105 | 57.14% | 100/100 | 3 | True |

## 2. 共享记忆与决策留痕

- 后端状态快照：`{"artifacts": 2, "conversations": 2, "knowledge_base": 1, "memories": 14, "quota": {"context_searches": 4, "conversation_turns": 8, "knowledge_base_searches": 0, "memory_adds": 14, "memory_searches": 2}, "token_usage": 8}`
- `context_search` 一次调用并行检索 memory / knowledge_base / conversation 三桶并返回 `match_quality` 与 `agent_hint`。
- Implementer 写入的 `[LEARNED]` 约定由 Reviewer 跨 agent namespace 检索命中（见上表最后一列）。
- 每次 agent 行动通过 `conversation_add_message` 记录 reasoning + plan + 确定性 seed，并通过 `track_token_usage` 归因 token。

## 3. 诚实验证边界

- 已验证：Python 3.12 本地零依赖运行、确定性输出、双后端工具面、测试全过。
- 未验证：Meko Cloud 真实 API 调用、HackerEarth 提交、Demo Day 形式、奖金到账（已验证营收 ¥0）。
- 仍未验证：HackerEarth 提交页条款与报名提交、Demo Day 形式、2 月确切公布日、奖金到账（已验证营收 ¥0）。

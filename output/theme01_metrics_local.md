# Theme 01 · Before vs After 度量（确定性代理口径）

> 数据源：`output/demo.json`（backend=`local`，local backend verified; meko-cloud integration not verified）
> 口径声明：token 为 `ceil(chars/4)` 代理值，非真实 tokenizer；P0 红线覆盖为「无共享 datapack → 0 条检索命中」与「Meko 共享记忆 → 真实命中」的对照，非真实生产违规事故统计；重复灌输次数按 4 角色 × 12 条约定确定性计算。

## 1. 重复约定灌输（repeated prompts 代理）

| 指标 | Before（无 Meko 共享 datapack） | After（Meko 单一 datapack） | 下降 |
|---|---:|---:|---:|
| 约定灌输次数（4 agents × 12 条约定） | 48 | 12 | 75.0% |

## 2. 逐变更对照（真实 MCP 回执派生）

| Change | Risk | Baseline tokens | Shared tokens | Token saving | P0 红线覆盖 Before→After | 命中约定数 | Quality | 跨 agent 记忆可见 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| CHG-01 | BLOCK | 248 | 117 | 52.82% | 0→6 | 8 | 100/100 | True |
| CHG-02 | GO | 245 | 105 | 57.14% | 0→0 | 0 | 100/100 | True |

## 3. 未验证/不可主张

- 未接入第三方真实编码工具（Claude Code / Cursor / Codex），故「≥2 个不同编码 agent 产出一致代码」仅以 4 个自研确定性角色 + 官方 `meko agent connect` 配置模板覆盖，见 `docs/07-多工具连接与主题01对齐.md`。
- 未测量真实生产违规数、真实 LLM tokenizer 计数、真机延迟与费用；无奖金到账（已验证营收 ¥0）。
